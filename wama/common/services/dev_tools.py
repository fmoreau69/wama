"""
Outils de DÉVELOPPEMENT de WAMA — la surface du serveur MCP « wama-dev » (ROADMAP §8d Phase 3,
étape 3).

⚠ CE MODULE N'EST JAMAIS CHARGÉ DANS LE PROCESS DE PRODUCTION. ROADMAP §16 : « outils dev/admin
dans un serveur MCP séparé/process distinct, JAMAIS chargés dans le process prod (défense en
profondeur > simple scope de jeton) ». Seul `run_mcp_server --surface dev` l'importe ; il n'est
ni dans `TOOL_REGISTRY` ni importé par `tool_api`. `tests_mcp_dev_tools` le garde.

CE QU'IL OUVRE (décision Fabien du 2026-09-15 : « rôles + bac à sable ») :
  • les RÔLES wama-dev-ai (librarian, model, scout, integrator, codegen) — ils écrivent une
    PROPOSITION dans `wama-dev-ai/outputs/` (PENDING_HUMAN_VALIDATION) et n'appliquent rien ;
  • le BAC À SABLE (`app_sandbox` : create, substitute, revert, remove, list) — l'app d'origine
    n'est jamais modifiée ;
  • le HARNAIS `app_regen_check`, SANS `--force` : sa garde (refus sur dev/main) reste entière ;
  • le RECHARGEMENT de gunicorn, qu'exigent create/remove/revert.

CE QU'IL NE FAIT PAS : appliquer une proposition sans l'accord d'un administrateur (write_back,
écriture dans `wama/` : `decide_task_output`, palier 1 du 2026-12-26), commiter — git y est en lecture —,
installer une librairie. La règle écrite en tête des outils de plan de `tool_api` vaut ici :
l'agent propose, l'humain valide.

TÂCHES LONGUES : un rôle ou une création de jumelle dure des minutes, bien au-delà du délai d'un
appel d'outil. Chaque lancement devient une TÂCHE détachée — journal et code de retour écrits
sous `logs/dev_jobs/` —, l'outil rend son identifiant et `dev_job_status` la suit. Les fichiers
survivent au redémarrage du serveur.

ARGUMENTS : chaque rôle déclare ceux qu'il admet ; tout autre est REFUSÉ, jamais transmis. Une
valeur qui commence par `-` (elle serait lue comme une option) ou contient un caractère de
contrôle est refusée. La commande est une liste d'arguments, jamais une chaîne interprétée.

DROITS : développeurs et administrateurs (`accounts.permissions.is_developer`), vérifiés à
CHAQUE appel — la liste des outils n'est qu'un confort.
"""
from __future__ import annotations

import inspect
import json
import logging
import os
import re
import shlex
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings

# L'EFFET de chaque outil se déclare sur sa fonction, comme au registre de l'assistant (la même
# marque, `tool_effect`) : il part en annotations MCP et dit au moteur ce qu'un sous-agent peut
# appeler (2026-12-01, `WAMA_HARNESS §9` T3). Le sens de l'import reste celui du §16 : ce module
# lit `tool_api`, jamais l'inverse.
from wama.tool_api import READ, WRITE, tool_effect

logger = logging.getLogger(__name__)

#: Rôles lançables et arguments ADMIS pour chacun. Nom = option CLI sans `--`, tirets en
#: soulignés ; `bool` = option sans valeur.
ROLES = {
    'librarian':  {'script': 'run_librarian.py',
                   'args': {'dist': str, 'repo': str, 'version': str, 'apart': bool}},
    'model':      {'script': 'run_model_manifest.py',
                   'args': {'catalog': str, 'hf': str, 'force': bool}},
    # `seed_candidate` / `candidate` (2026-09-29) : les deux options qui branchent le scout et
    # l'integrator sur la ROUTE D'INSTALLATION (candidat `proposed:` → bouton « Installer »)
    # existent en CLI depuis le 19/09 ; la surface dev ne les admettait pas, et l'assistant ne
    # pouvait donc produire que des fichiers d'`outputs/` qui se périment.
    'scout':      {'script': 'run_scout.py',
                   'args': {'hf': str, 'dry_run': bool, 'seed_candidate': bool}},
    'integrator': {'script': 'run_integrator.py',
                   'args': {'manifest': str, 'candidate': str, 'need': str, 'dry_run': bool}},
    # `applies` : la commande qui APPLIQUE la sortie du rôle, AU TERMINAL — le geste du
    # superviseur, que la surface n'expose pas ; la supervision la DIT (`supervision_builtin`).
    # `explains` : la lecture de CE QUE la commande ferait de cette sortie, sans rien écrire
    # (`{applicable, reason, app, title, summary}`) — ses propres gardes ; la supervision le montre.
    # `decides` : le geste `(user, sortie, accept) -> {done, reason?}` qui l'applique ou la refuse
    # DEPUIS la supervision (2026-12-03, décision de Fabien pour la glu du bac à sable) ; un rôle
    # qui n'en déclare pas reste au terminal.
    'codegen':    {'script': 'run_codegen.py',
                   'args': {'app': str, 'task': str, 'truth': str},
                   'applies': 'manage.py app_sandbox glue <app> <sortie>',
                   'explains': 'wama.common.management.commands.app_sandbox:glue_plan',
                   'decides': 'wama.common.management.commands.app_sandbox:decide_glue'},
    # Marche B2 (2026-09-29) : écrit le BACKEND d'un modèle installé ; sa proposition se valide
    # au model manager, qui seul l'écrit dans wama/common/backends/.
    'backend':    {'script': 'run_backend.py',
                   'args': {'catalog': str, 'dry_run': bool, 'no_smoke': bool, 'compact': bool}},
    # Tâche de DÉVELOPPEMENT (2026-10-15, décision de Fabien : levée progressive de la règle
    # « wama-dev-ai ne touche pas au code ») — l'autre voie, à côté de la génération et de
    # l'intégration. Lecture seule, ou édits PROPOSÉS ; `--apply` n'est volontairement pas admis.
    # `decides` depuis le 2026-12-25 (Fabien : « les propositions de révision de code en dev dans
    # wama, que j'aimerais que l'on débloque […] tenter le debug et le dev léger depuis l'assistant
    # sans passer par Claude ») : la proposition s'applique d'ici, par un ADMINISTRATEUR, après son
    # accord — le bouton de la supervision ou `decide_pending` dans l'assistant. La commande reste
    # celle du terminal (`--apply`) : mêmes contrôles refaits, rien n'est commité. Depuis le 2026-12-26
    # (palier 1) : une ZONE par fichier (`dev_write_rules`), un test qui prouve chaque modification de
    # code, lancé après l'application, et une annulation (`dev_undo_task`).
    'task':       {'script': 'run_task.py',
                   'args': {'task': str, 'files': str, 'write': bool},
                   'applies': 'wama-dev-ai/run_task.py --apply <sortie>',
                   'explains': 'wama.common.services.dev_tools:task_output_plan',
                   'decides': 'wama.common.services.dev_tools:decide_task_output'},
    # Brouillon du manifeste `app` d'une app NOUVELLE (2026-10-15, même décision) : le maillon de
    # la route « dépôt → app » qu'aucun rôle ne produisait (ROUTE §10.5). L'app naît ensuite par
    # `dev_sandbox(action="create", manifest=…)`, dans le bac à sable.
    'app':        {'script': 'run_app_manifest.py',
                   'args': {'key': str, 'need': str, 'like': str, 'requires': str,
                            'dry_run': bool}},
    # La chaîne « dépôt → app » en UNE tâche : librarian → app → naissance au bac à sable. Les fins
    # de tâche sont annoncées, elles ne relancent pas l'assistant — rôle par rôle, la route
    # attendait un « continue » humain à chaque marche.
    'repo_app':   {'script': 'run_repo_app.py',
                   'args': {'repo': str, 'key': str, 'need': str, 'like': str,
                            'no_sandbox': bool}},
}
SANDBOX_ACTIONS = ('create', 'fork', 'substitute', 'revert', 'remove', 'list')

_UNSAFE_CHARS = re.compile(r'[\x00-\x1f]')
#: La forme d'un identifiant de tâche (`start_job`) — lue aussi par le contrôle des tours
#: inventés de l'assistant (`assistant_engine._unsourced_job_ids`).
JOB_ID_FORM = r'\d{8}-\d{6}-[0-9a-f]{6}'
_JOB_ID = re.compile(rf'^{JOB_ID_FORM}$')
#: Le dossier des sorties de rôles, tel qu'un journal ou une tâche le nomment.
OUTPUTS_PATH = 'wama-dev-ai/outputs/'
_OUTPUT_LINE = re.compile(rf'({re.escape(OUTPUTS_PATH)}[^\s\'"]+\.json)')
LOG_TAIL_CHARS = 6000


class DevToolError(ValueError):
    """Refus LISIBLE — rendu comme `{'error': …}`, jamais comme une trace."""


def base_dir() -> Path:
    return Path(settings.BASE_DIR)


def jobs_dir() -> Path:
    path = base_dir() / 'logs' / 'dev_jobs'
    path.mkdir(parents=True, exist_ok=True)
    return path


def outputs_dir() -> Path:
    return base_dir() / 'wama-dev-ai' / 'outputs'


#: Longueur maximale d'une valeur passée en option de ligne de commande à un rôle.
MAX_VALUE_CHARS = 500
#: La tâche en clair du rôle `task` : une cause, un changement et son test ne tiennent pas en 500
#: caractères. Essai du 2026-12-26 : trois refus de suite, et l'assistant, à force de raccourcir, a
#: perdu `write=true` au quatrième appel — il annonçait un correctif, le rôle n'a fait que lire.
MAX_TASK_CHARS = 4000


def _clean(value, name: str, most: int = MAX_VALUE_CHARS) -> str:
    # Le refus dit POURQUOI (2026-10-12, fil Discord #43) : « valeur refusée : 'Permettre à
    # l'API assistant de lire le contenu texte des sor' » ne disait ni la longueur ni la règle,
    # et le modèle a dû deviner en raccourcissant au hasard.
    text = str(value)
    if not text:
        reason = "valeur vide"
    elif len(text) > most:
        reason = f"{len(text)} caractères, {most} au plus"
    elif _UNSAFE_CHARS.search(text):
        reason = "saut de ligne ou caractère de contrôle — une seule ligne"
    elif text.startswith('-'):
        reason = "commence par « - » (lu comme une option)"
    else:
        return text
    raise DevToolError(f"valeur refusée pour « {name} » ({reason}) : {text[:60]!r}…")


# ── Construction des commandes — une LISTE d'arguments, jamais une chaîne ───────────────────

#: Options COMMUNES à tous les rôles (`role_utils.add_llm_arguments`), admises quel que soit le rôle :
#: `llm_timeout`, le délai d'attente de la réponse du modèle en secondes — une règle de WAMA (600 à
#: 1800 s selon le rôle), relevée au besoin, 0 = aucune limite (2026-11-10, Fabien).
#: `num_ctx`, la fenêtre d'un modèle LOCAL en jetons (16 384 ou 32 768 selon le rôle).
COMMON_ROLE_ARGS = {'llm_timeout': int, 'num_ctx': int}


def role_command(role: str, args=None, provider: str = '', model: str = '') -> list:
    spec = ROLES.get(role)
    if spec is None:
        raise DevToolError(f"rôle inconnu : {role!r} (connus : {', '.join(sorted(ROLES))})")
    # Vécu le 2026-10-15 : `args="repo=…, key=…"` (une CHAÎNE) rendait une erreur Python brute
    # (« 'str' object has no attribute 'items' ») — le modèle s'est corrigé seul, au jugé.
    if args is not None and not isinstance(args, dict):
        raise DevToolError(f"`args` doit être un OBJET {{nom: valeur}} — ex. "
                           f"{{\"{next(iter(spec['args']))}\": \"…\"}} —, pas une chaîne")
    argv = [sys.executable, str(base_dir() / 'wama-dev-ai' / spec['script'])]
    for name, value in (args or {}).items():
        kind = spec['args'].get(name) or COMMON_ROLE_ARGS.get(name)
        if kind is None:
            raise DevToolError(f"argument « {name} » non admis pour le rôle {role} "
                               f"(admis : {', '.join(sorted({**spec['args'], **COMMON_ROLE_ARGS}))})")
        option = '--' + name.replace('_', '-')
        if kind is bool:
            if value in (True, 'true', 'True', '1', 1):
                argv.append(option)
            continue
        if kind is int:
            try:
                value = int(value)
            except (TypeError, ValueError):
                raise DevToolError(f"« {name} » : un nombre entier attendu, pas {value!r}") from None
            if value < 0:
                raise DevToolError(f"« {name} » : {value} — un nombre positif (0 = aucune limite)")
        if (role, name) == ('task', 'task'):
            # Une prose : ses retours à la ligne deviennent des espaces, au lieu d'un refus.
            argv += [option, _clean(' '.join(str(value).split()), name, MAX_TASK_CHARS)]
            continue
        argv += [option, _clean(value, name)]
    if provider:
        argv += ['--provider', _clean(provider, 'provider')]
    if model:
        argv += ['--model', _clean(model, 'model')]
    return argv


def role_model(user, provider: str = '', model: str = '') -> dict:
    """Le modèle d'un rôle, TIRÉ pour le compte qui le lance : `{'key', 'provider', 'model'}` —
    `provider`/`model` sont ce que le rôle reçoit en `--provider`/`--model`.

    POURQUOI ICI (2026-10-13). Le rôle est un process détaché : il ne connaît pas le compte, et
    son propre tirage (`role_utils.resolve_model`) se faisait donc SANS lui — local seulement, le
    profil cloud et les clés de l'utilisateur ignorés ; un `provider` distant prenait le modèle
    par défaut du fournisseur, hors niveau développement. La surface, elle, connaît le compte :
    elle tire avec la brique commune (`development_models.development_model`, au-dessus du
    sélecteur `select_model`) et passe le modèle RÉSOLU. Un seul tirage : le modèle que la fiche
    annonce est celui qui répond.

    `provider` borne le tirage à ce fournisseur ; `model` est un choix, respecté s'il a le niveau,
    REFUSÉ sinon, avec la raison et les modèles qui l'ont (décision de Fabien, 2026-12-24 : il était
    remplacé par le tirage, et `note` — puis `model_note` sur la fiche du lancement — le disait)."""
    from wama.common.services.development_models import development_model, development_refusal
    from wama.common.utils.model_keys import catalog_key, split_key

    requested = catalog_key(_clean(model, 'model'), provider or 'ollama') if model else None
    key = development_model(user, requested, source=provider)
    if not key:
        raise DevToolError(development_refusal(user, source=provider, requested=requested or ''))
    source, model_id = split_key(key)
    return {'key': key, 'provider': source, 'model': model_id}


def sandbox_manifest(path: str) -> str:
    """Le manifeste d'où une app naît DE ZÉRO — un brouillon du corpus (`manifests/app_drafts/`)
    ou une sortie du rôle `app` (`wama-dev-ai/outputs/app_*.manifest.json`), rien d'autre : la
    surface ne fait pas naître une app d'un fichier quelconque du disque."""
    from wama.common.manifests.codegen.pipeline_decl import DRAFTS_DIR
    rel = _clean(path, 'manifest').replace('\\', '/').removeprefix('./')
    full = (base_dir() / rel).resolve()
    drafts = (base_dir() / DRAFTS_DIR).resolve()
    allowed = (full.parent == drafts and full.suffix == '.json') or (
        full.parent == outputs_dir().resolve() and full.name.startswith('app_')
        and full.name.endswith('.manifest.json'))
    if not allowed or not full.is_file():
        raise DevToolError(f"manifeste refusé : {rel!r} — un brouillon de manifests/app_drafts/ "
                           "ou une sortie du rôle app (wama-dev-ai/outputs/app_*.manifest.json)")
    return full.relative_to(base_dir()).as_posix()


def sandbox_command(action: str, app: str = '', target: str = '', owner: str = '',
                    manifest: str = '') -> list:
    if action not in SANDBOX_ACTIONS:
        raise DevToolError(f"action inconnue : {action!r} (connues : {', '.join(SANDBOX_ACTIONS)})")
    argv = [sys.executable, str(base_dir() / 'manage.py'), 'app_sandbox', action]
    if action == 'create' and manifest:
        argv += ['--from-manifest', sandbox_manifest(manifest)]
        if owner:
            argv += ['--owner', _clean(owner, 'owner')]
        return argv
    if action != 'list':
        if not app:
            raise DevToolError(f"« {action} » exige `app` (app source pour create, "
                               f"label de jumelle sinon)")
        argv.append(_clean(app, 'app'))
    if action in ('substitute', 'revert'):
        if not target:
            raise DevToolError(f"« {action} » exige `target` (apps, urls, models, params, "
                               f"tasks, views, templates)")
        argv.append(_clean(target, 'target'))
    if action == 'fork' and target:
        argv.append(_clean(target, 'target'))
    if action in ('create', 'fork') and owner:
        argv += ['--owner', _clean(owner, 'owner')]
    return argv


def regen_check_command(app: str) -> list:
    """`--force` n'est JAMAIS ajouté : la garde du harnais (refus sur dev/main) reste entière."""
    return [sys.executable, str(base_dir() / 'manage.py'), 'app_regen_check',
            _clean(app, 'app'), '--json']


# ── Tâches détachées ─────────────────────────────────────────────────────────────────────────

#: Ce que le résultat d'un lancement dit au modèle (2026-10-12, fil Discord #43) : l'assistant
#: suivait la tâche DANS son tour — cinq `dev_job_status` d'affilée, six minutes pendant
#: lesquelles il ne répondait à rien. La fin arrive désormais d'elle-même (`notify_finished_jobs`).
JOB_STARTED_NOTICE = ("Tâche lancée en ARRIÈRE-PLAN. Ne la suis pas dans ce tour : réponds "
                      "maintenant à l'utilisateur. Sa fin sera annoncée dans ce fil et dans les "
                      "notifications de WAMA ; dev_job_status ne sert que si l'utilisateur "
                      "demande où elle en est. Ce qu'elle rend y arrivera sans que tu sois "
                      "rappelé : ne promets pas d'y revenir de toi-même — si l'utilisateur attend que "
                      "tu le commentes ou le compares, dis-lui de te le demander à son arrivée.")


def start_job(user, tool: str, argv: list, env: dict = None, shown: list = None,
              proves: str = '') -> dict:
    """Lance `argv` détaché ; le journal et le code de retour sont écrits à côté de la fiche.

    `env` : l'environnement du process (sinon celui du serveur) — un SECRET y passe (jeton
    personnel de Claude Code), jamais dans `argv`, qui est écrit dans la fiche et le script.
    `shown` : la commande telle que la fiche la montre (par défaut `argv` sans l'exécutable).
    `proves` : la proposition APPLIQUÉE que cette tâche vérifie — sa fin le dit (`_proof_line`)."""
    job_id = datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:6]
    directory = jobs_dir()
    log, rc = directory / f'{job_id}.log', directory / f'{job_id}.rc'
    script = f"{shlex.join(argv)} > {shlex.quote(str(log))} 2>&1; echo $? > {shlex.quote(str(rc))}"
    proc = subprocess.Popen(['bash', '-c', script], cwd=str(base_dir()), env=env,
                            start_new_session=True, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    meta = {'id': job_id, 'tool': tool, 'command': shown if shown is not None else argv[1:],
            'user': getattr(user, 'username', ''), 'pid': proc.pid,
            'started_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            **({'proves': proves} if proves else {})}
    (directory / f'{job_id}.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1),
                                              encoding='utf-8')
    return {'job_id': job_id, 'status': 'running', 'tool': tool, 'next_step': JOB_STARTED_NOTICE}


def _job_alive(pid, job_id: str) -> bool:
    """Le processus `pid` est-il encore CELUI de la tâche ? Un numéro se réattribue : après un arrêt
    de la machine, une tâche morte sans code de retour se lisait « en cours » dès qu'un autre
    processus portait le sien (deux fiches réelles, 2026-12-04) — et tenait toutes les routes. Sa
    ligne de commande nomme son fichier de retour (`start_job`) ; sans `/proc`, le numéro seul."""
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError, TypeError):
        return False
    try:
        return f'{job_id}.rc'.encode() in Path(f'/proc/{int(pid)}/cmdline').read_bytes()
    except OSError:
        return not Path('/proc').is_dir()


def job_state(job_id: str, with_log: bool = True) -> dict:
    if not _JOB_ID.match(job_id or ''):
        raise DevToolError(f"identifiant de tâche invalide : {job_id!r}")
    directory = jobs_dir()
    meta_path = directory / f'{job_id}.json'
    if not meta_path.exists():
        raise DevToolError(f"tâche inconnue : {job_id}")
    try:
        state = json.loads(meta_path.read_text(encoding='utf-8'))
    except ValueError as exc:
        raise DevToolError(f"fiche illisible : {job_id} ({exc})") from exc
    rc_path, log_path = directory / f'{job_id}.rc', directory / f'{job_id}.log'
    if rc_path.exists():
        code = rc_path.read_text(encoding='utf-8').strip()
        state['status'] = 'done' if code == '0' else 'failed'
        state['returncode'] = int(code) if code.lstrip('-').isdigit() else code
    else:
        # Sans code de retour : vivant = en cours ; mort = interrompu (serveur ou machine arrêtés).
        state['status'] = 'running' if _job_alive(state.get('pid'), job_id) else 'interrupted'
    if with_log and log_path.exists():
        text = log_path.read_text(encoding='utf-8', errors='replace')
        # Son journal, tel que `dev_read_log` le prend : il se devinait (2026-12-26, trois chemins faux).
        state['log'] = f'{directory.name}/{log_path.name}'
        state['log_tail'] = text[-LOG_TAIL_CHARS:]
        state['outputs'] = sorted(set(_OUTPUT_LINE.findall(text)))
        if state.get('tool') == 'operation:tests' and 'returncode' in state:
            from wama.common.services.dev_write_rules import test_verdict
            state['verdict'] = test_verdict(_ANSI.sub('', text), state['returncode'])
            if state['verdict'] == 'red':
                state['failures'] = failed_tests(text)
        if str(state.get('tool', '')).startswith(CLAUDE_CODE_TOOL) and state['status'] != 'running':
            # Le journal d'une tâche Claude Code EST sa réponse JSON : on la lit comme l'appel
            # synchrone (`claude_code.read_output`), pas comme une fin de journal brute.
            from wama.common.services.claude_code import read_output
            answer = read_output(text)
            # ENTIÈRE : chaque lecteur la borne en le DISANT (`cut_with_notice`) — elle était
            # coupée ici à 6 000 caractères, sans marque.
            state['response'] = answer.get('texte') or answer.get('error') or ''
            if state.get('returncode') == 124 and not answer.get('texte'):
                # Le code de `timeout` : la cause est connue, « n'a rien renvoyé » la taisait.
                state['response'] = (f'Claude Code arrêté par WAMA au bout de {CLAUDE_CODE_JOB_TIMEOUT_S // 60} min, '
                                     'le délai d\'une tâche détachée, sans avoir rendu de réponse.')
            state['model'] = answer.get('modele', '')
            state['cost_usd'] = answer.get('cout_usd')
    return state


# ── La FIN d'une tâche, annoncée — plus jamais suivie dans un tour (2026-10-12) ────────────────

#: Une fin plus ancienne n'est plus annoncée (serveur arrêté longtemps) : elle reste lisible par
#: `dev_list_jobs`, mais une notification de la veille surprendrait plus qu'elle n'aiderait.
NOTIFY_MAX_AGE_S = 6 * 3600
#: Intervalle du veilleur (s) — celui de la relève des canaux (`gateway.core.FOLLOW_UP_INTERVAL_S`).
WATCH_INTERVAL_S = 15


#: Le corps d'une notification de fin de tâche SANS rapport (journal, tests rouges, propositions).
SUMMARY_CHARS = 1500


def cut_with_notice(text: str, limit: int, job_id: str) -> str:
    """`text` borné à `limit`, la coupure DITE avec le geste qui donne la suite (2026-10-30, fil
    Discord n° 43) : un rapport de Claude Code coupé en silence au milieu d'une phrase, puis une
    « suite » INVENTÉE par l'assistant — rien ne lui disait qu'elle existait, ni où la lire."""
    from wama.common.utils.text_cut import cut_text
    return cut_text(text, limit, lambda left: f"rapport tronqué : {left} caractères de plus — "
                                              f"`dev_read_report` avec job_id={job_id} le donne en entier")


#: Ce que laisse une tâche Claude Code AVEC écriture, dit par la DONNÉE (2026-11-01, fil Discord
#: n° 43). Le rapport, coupé à `SUMMARY_CHARS`, avait perdu sa dernière phrase (« relancer
#: gunicorn et les workers ») ; sur « je valide », le modèle a INVENTÉ une proposition « à valider
#: en base » et un `validate_and_apply` qui n'existent pas. Une tâche Claude Code n'écrit aucune
#: proposition : ses changements sont déjà dans les fichiers.
CLAUDE_CODE_WRITE_NOTE = (
    "Rien à valider ni à appliquer : ce que Claude Code a modifié est DÉJÀ dans les fichiers du "
    "dépôt, non commité. Pour le servir, chaque processus se relance par control_service, après "
    "l'accord de l'utilisateur : 'web' (gunicorn), 'workers', 'gateway_discord', 'wama_mcp_dev' "
    "— un geste d'administrateur, exécuté par la surveillance des services. Rien ne se commite "
    "depuis WAMA : git y est en lecture (décision de Fabien, 2026-12-26), un développeur commite.")


def _write_note(state: dict) -> str:
    """La note ci-dessus pour une tâche `claude_code:write` terminée, sinon rien."""
    if state.get('tool') == f'{CLAUDE_CODE_TOOL}:write' and state.get('status') == 'done':
        return CLAUDE_CODE_WRITE_NOTE
    return ''


def _proof_line(state: dict) -> str:
    """Le verdict des tests lancés après une application, avec le geste qui le suit — la fin annoncée ne
    nommait ni la proposition ni son annulation (huitième relecture à neuf, 2026-12-26)."""
    if not state.get('proves'):
        return ''
    name = state['proves']
    from wama.common.services.backend_proposals import outputs_dir
    try:
        now = json.loads((outputs_dir() / Path(str(name)).name).read_text(encoding='utf-8')).get('status')
    except (OSError, ValueError):
        now = ''
    if now in ('UNDOING', 'UNDONE'):
        return f"La modification ({name}) a été ANNULÉE depuis : ce que ces tests ont dit d'elle ne vaut plus."
    if state.get('verdict') == 'green':
        return f"Les tests de la modification appliquée ({name}) sont VERTS ; rien n'est commité."
    if state.get('verdict') == 'unplayed':
        return (f"AUCUN test de la modification appliquée ({name}) n'a été joué : rien n'est vérifié. Lire le "
                "journal — une base de tests prise par une autre suite se relance (dev_run_operation, "
                "operation=tests) ; un contrôle ou un import cassé par la modification l'annule "
                f"(dev_undo_task, output={name}) ; un fichier sans test se complète.")
    verdict = 'ROUGES' if state.get('verdict') == 'red' else 'INTERROMPUS, sans verdict'
    return (f"Les tests de la modification appliquée ({name}) sont {verdict} : le code modifié est en place. "
            f"L'annuler : dev_undo_task, output={name} ; sinon les relancer ou proposer une correction.")


#: Un test rouge, son traceback, et ce qui le ferme (le trait du test suivant ou du bilan).
_RED_TEST = re.compile(r'^(?:ERROR|FAIL): \S+ \(([\w.]+)\).*?\n-{70}\n(.*?)(?=^={70}$|^-{70}$|\Z)', re.M | re.S)
#: L'erreur ferme le DERNIER traceback : la première ligne sans retrait après ses cadres. Cherchée par des
#: noms (« …Error »), une trace chaînée rendait l'erreur d'ORIGINE pour celle du test (`NoReverseMatch`,
#: `DoesNotExist`, `Http404` ne finissent pas ainsi — neuvième relecture à neuf, 2026-12-26).
_TRACEBACK = 'Traceback (most recent call last):'
_RED_CAUSE = re.compile(r'^[^\s].*', re.M)
_RED_LINE = re.compile(r'File "(?:[^"]*/)?((?:wama|wama_lab|wama_data)/[^"]+)", line (\d+)')
#: Au plus : une suite entière au rouge a une cause, pas cent.
MAX_RED_TESTS = 8


def failed_tests(log: str) -> list:
    """Les tests ROUGES d'un journal, chacun avec sa ligne et son erreur — « <test> — <fichier:ligne> :
    <erreur> ». Essai du 2026-12-26 : l'annonce ne donnait que le bilan (« errors=1 »), et l'assistant a
    DÉDUIT une erreur qui n'était pas celle du journal."""
    found = []
    for label, body in _RED_TEST.findall(_ANSI.sub('', log)):
        last = body.rsplit(_TRACEBACK, 1)[-1]
        cause = found_cause.group() if (found_cause := _RED_CAUSE.search(last)) else 'cause non lue'
        places = _RED_LINE.findall(last) or _RED_LINE.findall(body)
        place = f"{places[-1][0]}:{places[-1][1]} : " if places else ''
        found.append(f"{label} — {place}{cause.strip()[:300]}")
    more = len(found) - MAX_RED_TESTS
    return found[:MAX_RED_TESTS] + ([f"… et {more} autre(s)"] if more > 0 else [])


def _job_summary(state: dict) -> str:
    """Le corps de la notification : la réponse (Claude Code), les propositions écrites (rôles),
    sinon la fin du journal — de quoi décider sans rouvrir la tâche.

    Un rapport y est ENTIER (2026-12-26, essai de Fabien sur Discord) : coupé ici à 1 500 caractères
    — 37 des 39 rapports gardés les dépassaient —, il l'était aussi dans le fil et dans la page de la
    discussion, et la suite n'existait nulle part pour lui. Qui l'affiche le borne
    (`notification_panel.shown_body`, `gateway.core`)."""
    if state.get('response'):
        note = _write_note(state)
        # La note EN TÊTE : c'est la fin du rapport qu'un affichage borné emporte.
        return (f"{note}\n\n" if note else '') + state['response']
    lines = [proof] if (proof := _proof_line(state)) else []
    lines += state.get('failures') or []
    if state.get('outputs'):
        lines.append("Propositions écrites (en attente de validation) : "
                     + ', '.join(state['outputs']))
        for key, step in integration_step(state['outputs']).items():
            lines.append(f"Route d'intégration de {key} — étape suivante : {step['next_step']} "
                         f"→ {step['human_gesture']}")
            if step.get('followed'):
                lines.append("WAMA mène cette route : la décision prise, l'étape d'après part seule.")
    elif state.get('verdict') == 'unplayed' and not lines:
        lines.append("Aucun test n'a été joué.")
    if state['status'] != 'done' or state.get('verdict') == 'unplayed' or not lines:
        tail = log_lines(state, 6)
        if tail:
            lines.append('\n'.join(tail))
    return cut_with_notice('\n'.join(lines), SUMMARY_CHARS, state.get('id', ''))


#: Une couleur de terminal (une librairie en pose dans son journal) : du bruit dans une cause.
_ANSI = re.compile(r'\x1b\[[0-9;]*m')


def log_lines(state: dict, count: int) -> list:
    """Les `count` dernières lignes UTILES du journal d'une tâche (`job_state(with_log=True)`) —
    sans avertissement ni couleur de terminal : ce qui dit comment elle a fini. La dernière est la
    CAUSE d'un échec, que la fin d'une route cite (`dev_routes`) comme la notification de la tâche."""
    lines = [_ANSI.sub('', line).strip() for line in (state.get('log_tail') or '').splitlines()]
    return [line for line in lines
            if line and 'Warning' not in line and 'warn(' not in line][-count:]


#: L'ancre de la file « Propositions à valider », la même sur toute page de registre : l'id par
#: défaut de la brique commune (`common/_proposals_queue.html`, 2026-11-08).
PROPOSALS_ANCHOR = 'wamaProposals'


def proposals_page(manifest_kind: str) -> str:
    """La page où se décide une proposition de ce kind — celle du registre qui le DÉCLARE
    (`Registry.manifest_kind` → `url_name` : une librairie aux librairies, un modèle au model
    manager ; décision de Fabien, 2026-11-07, `WAMA_VOLETS §2`), ancrée sur la file. Le model
    manager pour un kind qu'aucun registre ne déclare (sa file montrait toutes les familles)."""
    from django.urls import reverse

    from wama.common import registries
    url_name = next((r.url_name for r in registries.REGISTRIES.values()
                     if manifest_kind and r.manifest_kind == manifest_kind and r.url_name),
                    'model_manager:index')
    return f"{reverse(url_name)}#{PROPOSALS_ANCHOR}"


def proposals_url(outputs) -> str:
    """La page où se DÉCIDE ce qu'une tâche a proposé — la file de la page de son registre, ancrée
    — quand au moins une de ses sorties y attend : un manifeste au magasin (`proposals.pending`,
    désigné par sa sortie d'`outputs/`) ou un backend (`backend_proposals.pending`, décidé au
    model manager avec son modèle). Sinon '' : une sortie que rien ne liste (codegen, tâche) n'a
    pas de page de décision (2026-11-05, demande de Fabien : la notification du librarian n'avait
    pas de bouton « Ouvrir »)."""
    outputs = [str(o) for o in (outputs or [])]
    if not outputs:
        return ''
    try:
        import wama.common.manifests.proposals as proposals
        import wama.common.services.backend_proposals as backend_proposals
        names = {Path(o).name for o in outputs}
        if any(b.get('file') in names for b in backend_proposals.pending()):
            return proposals_page('model')
        kinds = sorted(set(proposals.pending().filter(source__ref__in=outputs)
                           .values_list('manifest_kind', flat=True)))
        return proposals_page(kinds[0]) if kinds else ''
    except Exception:
        logger.debug("[dev_tools] page des propositions indéterminable", exc_info=True)
        return ''


def job_open_url(outputs) -> str:
    """Ce que « Ouvrir » montre de la fin d'une tâche de développement : la page où se DÉCIDE ce
    qu'elle a proposé (`proposals_url`), sinon le fil de l'assistant — c'est là que la fin est
    racontée et que le rapport entier se demande (`dev_read_report`). Décision de Fabien,
    2026-11-12 (« pour le moment ») : 74 notifications de tâche n'avaient rien à ouvrir ; une page
    de rapport viendra avec l'app de consultation du code (vision, non construite)."""
    from django.urls import reverse
    return proposals_url(outputs) or reverse('home')


def notify_finished_jobs() -> int:
    """Annonce, une fois, chaque tâche de développement TERMINÉE : une notification DANS WAMA
    (cloche du web) que la passerelle relaie dans le fil d'où la tâche a été demandée — le chemin
    des tâches d'app (`notify_job_end` → `gateway.core.collect_job_follow_ups`), sans en écrire un
    second. Marque la fiche (`notified`) ; rend le nombre de notifications créées."""
    import time

    from django.contrib.auth import get_user_model

    from wama.common.utils.notifications import DEV_JOB_APP, DEV_JOB_TYPE, notify_in_app

    created = 0
    for meta_path in jobs_dir().glob('*.json'):
        try:
            meta = json.loads(meta_path.read_text(encoding='utf-8'))
            rc_path = meta_path.with_suffix('.rc')
            if meta.get('notified'):
                continue
            if not rc_path.exists():
                # Une tâche INTERROMPUE (machine ou serveur arrêtés) finit sans code de retour : elle ne
                # s'annonçait jamais (2026-12-26). Le code se relit après l'état : une fin entre les deux
                # n'est pas une interruption.
                if job_state(meta['id'], with_log=False)['status'] != 'interrupted' or rc_path.exists():
                    continue
                ended = meta_path.stat().st_mtime
            else:
                ended = rc_path.stat().st_mtime
            meta['notified'] = True
            if time.time() - ended <= NOTIFY_MAX_AGE_S:
                user = get_user_model().objects.filter(username=meta.get('user', '')).first()
                if user is not None:
                    state = job_state(meta['id'])
                    success = state['status'] == 'done'
                    title = (f"Tâche de développement « {meta.get('tool', '')} » "
                             f"{'terminée' if success else 'interrompue' if state['status'] == 'interrupted' else 'en échec'}")
                    created += notify_in_app([user], 'job_done' if success else 'job_failed',
                                             title, body=_job_summary(state),
                                             url=job_open_url(state.get('outputs')),
                                             app=DEV_JOB_APP, object_type=DEV_JOB_TYPE,
                                             object_id=meta['id'])
            meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding='utf-8')
        except Exception:
            logger.exception("[dev_tools] fin de tâche non annoncée : %s", meta_path.name)
    return created


def start_job_watcher() -> None:
    """Le veilleur des fins de tâche, dans le process du serveur de développement — celui qui
    POSSÈDE les tâches (`run_mcp_server --surface dev`). Un fil démon ; une erreur n'arrête pas
    la ronde suivante. La même ronde fait avancer les routes de modèles menées (`dev_routes`)."""
    import threading
    import time

    from wama.common.services.dev_routes import advance_model_routes

    def watch():
        while True:
            try:
                for gesture in (notify_finished_jobs, advance_model_routes):
                    try:
                        gesture()
                    except Exception:
                        logger.exception("[dev_tools] ronde du veilleur en échec (%s)",
                                         gesture.__name__)
            finally:
                from django.db import connection
                connection.close()
            time.sleep(WATCH_INTERVAL_S)

    threading.Thread(target=watch, name='dev-job-watcher', daemon=True).start()


# ── Les outils ───────────────────────────────────────────────────────────────────────────────

@tool_effect(WRITE)
def dev_run_role(user, role: str, args: dict = None, provider: str = '', model: str = '') -> dict:
    """Lance un rôle wama-dev-ai en tâche de fond ; il écrit une PROPOSITION en attente de validation, n'applique rien.

    role : librarian (args dist | repo ; dist + version + apart: that version of a library WAMA
        already carries, proposed in the existing side environment closest to what it requires,
        tried there first — a new environment only when none takes it), model (catalog | hf, force), scout (hf, dry_run),
    integrator (manifest | candidate, need, dry_run), codegen (app = id d'une app du catalogue, task = NOM
    de sa tâche Celery comme read_document_task, truth = module:fonction de référence — écrit la
    GLU de cette seule tâche ; ce n'est PAS un rôle de modification générale du code : pour cela,
    le rôle task avec write=true), backend (catalog, dry_run, no_smoke, compact = matière
    réduite, une requête plus courte pour un fournisseur distant qui coupe les longues), task (tâche de
    DÉVELOPPEMENT par wama-dev-ai : task = la tâche en clair, files = chemins du dépôt séparés par
    des virgules, `chemin:début-fin` pour une tranche, 8 au plus ; sans write, réponse citée
    ligne par ligne ; write=true, édits PROPOSÉS et contrôlés — avec le fichier de tests montré (ou à
    créer) et les tests à lancer —, appliqués après l'explication et l'accord de l'utilisateur par decide_pending — kind role_proposal, id = le fichier de la sortie —, jamais
    par toi seul), app (BROUILLON du manifeste d'une app NOUVELLE : key =
    underscore_case libre, need = ce qu'elle fait, like = app existante la plus proche, requires =
    briques déjà produites `library:<clé>,model:<clé>` ; sa sortie *.manifest.json fait naître
    l'app par dev_sandbox create manifest=…), repo_app (la CHAÎNE entière en une tâche : repo =
    owner/name, key, need, like — librarian, brouillon app, naissance au bac à sable et
    rechargement ; no_sandbox = s'arrêter au brouillon). Valeurs d'une ligne,
    500 caractères au plus (4 000 pour la tâche du rôle task). Intégrer un modèle INSTALLÉ : model d'abord (manifeste : moteur,
    composants), validation au model manager, PUIS backend (il exige le moteur déclaré).
    Modèle : laisser vide = tirage du niveau développement pour ton compte (local, ou souverain
    selon ton profil). provider borne ce tirage à un fournisseur (ollama = local, charge le GPU ;
    albert…) ; model est un choix précis, REFUSÉ (jamais remplacé) s'il n'a pas le niveau — la
    raison nomme les modèles du niveau. Tout rôle admet
    llm_timeout = délai d'attente de la réponse du modèle en secondes (défaut du rôle, 600 à
    1800 ; 0 = aucune limite) — à relever pour un modèle local lent — et num_ctx = fenêtre
    d'un modèle LOCAL en jetons (16 384 ou 32 768 selon le rôle ; coûte de la VRAM). Rend job_id et le
    modèle retenu — la fin de la tâche est annoncée ; dev_read_output lit la proposition.
    """
    # Les arguments d'abord : on ne tire pas pour une commande refusée — et on n'y LIT rien avant
    # (un `args` écrit en texte y reçoit son refus lisible ; lu avant, il levait une erreur brute).
    role_command(role, args)
    resolved = None
    if role in CATALOG_ROLES and (args or {}).get('catalog'):
        # La clé du catalogue, exacte : un rôle lancé sur une clé écrite à peu près partait en
        # tâche de fond et échouait à sa première lecture, un tour plus tard (2026-12-02).
        resolved = catalog_argument(args['catalog'])
        if resolved.get('error'):
            return resolved
        args = {**args, 'catalog': resolved['key']}
    target = (args or {}).get('app') if role == 'codegen' else ''
    if (target or not _develops(user)) and (refused := _sandbox_development_refusal(user, target)):
        return refused
    chosen = role_model(user, provider, model)
    # Le COMPTE suit le rôle dans son process : sa clé et sa garde cloud servent l'appel.
    from wama.common.services.development_models import ROLE_USER_ENV
    env = {**os.environ, ROLE_USER_ENV: str(user.pk)}
    argv = role_command(role, args, chosen['provider'], chosen['model'])
    job = start_job(user, f'role:{role}', argv, env=env)
    if target:
        _record_participation(user, target)
    job['model'] = chosen['key']
    if role == 'task':
        # Le mode se DIT au lancement : une tâche de correction partie sans `write` ne rend qu'une
        # réponse, et l'utilisateur attendait un changement (essai du 2026-12-26).
        job['mode'] = ("écriture : des changements PROPOSÉS" if '--write' in argv else
                       "LECTURE SEULE : une réponse citée, aucun changement proposé — pour une "
                       "correction, relancer avec write=true")
    if resolved:
        job['catalog'] = resolved['key']
        if resolved.get('note'):
            job['catalog_note'] = resolved['note']
        # Ce qui reste de la route de CE modèle, rendu avec le lancement : l'état de la chaîne se
        # lit, il ne se récite pas d'un tour à l'autre (`tool_api.plan_model_integration`).
        if resolved.get('remaining'):
            job['route_remaining'] = resolved['remaining']
    return job


#: Ce que dit la zone d'un fichier à l'administrateur (`dev_write_rules.rule_for`).
ZONE_WORDS = {'sandbox': 'bac à sable', 'fix': 'correctif', 'generated': 'généré, refusé',
              'route': 'écrit par un rôle de la route, refusé', 'deep': 'dev profond, refusé'}


def task_output_plan(data: dict) -> dict:
    """Ce que `run_task.py --apply` ferait de la sortie `data` du rôle `task` — l'EXPLICATION que
    l'administrateur lit avant son « oui » (décision de Fabien du 2026-12-26 : « sur proposition et après
    explications ») : les fichiers et leur zone, ce que la proposition dit d'elle-même, les lignes qui
    touchent une garde, les tests lancés ensuite, l'annulation. Les contrôles (texte à remplacer encore
    unique, fichier qui se compile, diff inchangé) sont REFAITS par la commande sur le fichier du moment."""
    from wama.common.services import dev_write_rules as rules
    proposal = data.get('proposal') if isinstance(data.get('proposal'), dict) else {}
    edits = [e for e in proposal.get('edits') or [] if isinstance(e, dict)]
    paths = sorted({str(e.get('path')) for e in edits if e.get('path')}
                   or {str(f.get('path')) for f in data.get('files') or []
                       if isinstance(f, dict) and f.get('path')})
    asked = ' '.join(str(data.get('task') or '').split())
    if data.get('root'):
        # Une proposition faite dans un arbre JETABLE (`run_task.py --root`, mesure du code M7) ne
        # vise pas le dépôt : rien à décider ici, la commande la refuserait (revérification 2026-12-21).
        return {'applicable': False, 'app': '', 'title': 'Tâche de développement (arbre jetable)',
                'summary': '', 'reason': "proposée dans un arbre jetable de la mesure du code, pas pour le dépôt"}
    title = 'Tâche de développement' + (f" : {asked[:110]}" if asked else '')
    refused = [why for path in paths if (why := rules.refusal(path, base_dir()))]
    checks = [str(c) for c in data.get('mechanical_checks') or []]
    if refused or checks:
        # Une sortie que sa commande REFUSERAIT n'attend plus de décision (`supervision_builtin`).
        return {'applicable': False, 'app': '', 'title': title, 'summary': '',
                'reason': '; '.join(refused or checks)}
    zones = sorted({ZONE_WORDS[rules.rule_for(path, base_dir())] for path in paths})
    notes = [str(note) for note in data.get('guard_notes') or []]
    tests = [str(label) for label in proposal.get('tests') or [] if str(label).strip()]
    twin = ZONE_WORDS['sandbox'] in zones
    return {'applicable': True, 'reason': '', 'app': '', 'title': title,
            # Les gardes touchées EN TÊTE : une surface qui coupe un texte coupe sa fin.
            'summary': ((f"⚠ à lire avant de dire oui : {'; '.join(notes)} ; " if notes else '')
                        + (f"applique {len(edits)} modification(s) proposée(s) à "
                           f"{', '.join(paths) or 'ses fichiers'}" if edits or paths
                           else 'applique les modifications proposées')
                        + (f" ({', '.join(zones)})" if zones else '')
                        + (f" — {proposal['summary']}" if proposal.get('summary') else '')
                        + (f" ; tests lancés ensuite : {', '.join(tests)}" if tests else
                           " ; ⚠ aucun test nommé : rien ne vérifiera cette modification")
                        + (" ; perdue si la jumelle est régénérée (un défaut du code GÉNÉRÉ se corrige au "
                           "générateur)" if twin else '')
                        + " ; contrôles refaits sur le fichier du moment, annulable tant qu'il n'a pas "
                          "bougé (dev_undo_task), rien n'est commité")}


#: Le temps laissé à `run_task.py --apply` et `--undo` (contrôles refaits, fichiers écrits) : ni Django ni
#: modèle, une à quelques secondes. Sous le délai d'une requête web (`gunicorn_conf.py`, 120 s) : la
#: supervision appelle ce geste dans une requête, qui serait tuée avant lui (relecture à neuf).
TASK_APPLY_TIMEOUT_S = 90


def _run_task_command(flag: str, out_file: Path):
    """`run_task.py <flag> <sortie>` — la commande du terminal elle-même, sans Django : `subprocess.run`."""
    return subprocess.run([sys.executable, str(base_dir() / 'wama-dev-ai' / 'run_task.py'),
                           flag, str(out_file)], cwd=str(base_dir()), capture_output=True,
                          text=True, timeout=TASK_APPLY_TIMEOUT_S)


#: Ce qui reste possible quand la commande meurt en route : le texte d'avant est écrit AVANT la première
#: écriture (`run_task._apply_locked`), l'annulation l'accepte.
INTERRUPTED_ADVICE = ("une partie des fichiers a pu être écrite — dev_undo_task rend leur texte d'avant, ou "
                      "relire leur `git diff` ; la proposition est close, relancer le rôle pour en refaire une")


def _said(run) -> str:
    """Les lignes `[task]` d'une commande `run_task` — ce qu'elle dit d'elle-même."""
    return '\n'.join(line for line in (str(run.stdout) + '\n' + str(run.stderr)).splitlines()
                     if line.startswith('[task]'))


def decide_task_output(user, name: str, accept: bool) -> dict:
    """Le geste de la supervision sur une proposition du rôle `task` (`ROLES['task']['decides']`) :
    APPLIQUER — la commande du terminal elle-même, `run_task.py --apply`, qui refait chaque contrôle
    sur les fichiers d'aujourd'hui et n'écrit rien si un seul échoue, puis les tests que la proposition
    nomme, lancés en tâche de fond (`_verify_applied`) — ou REFUSER (la sortie passe `REJECTED`).
    `{done, reason?, written?, verification?, note?}`.

    Qui : un ADMINISTRATEUR seul — la proposition modifie le code de WAMA (la règle de `dev_read_code`).
    Rien n'est commité ; le diff se lit dans la proposition, l'application s'annule (`dev_undo_task`).
    Aucune relecture de Claude : l'administrateur lit l'explication (`task_output_plan`) et décide ; il
    demande la relecture quand il en doute (décision de Fabien du 2026-12-26).

    UNE décision à la fois par proposition (verrou du cache, relecture à neuf du 2026-12-25 : deux
    « Appliquer » rapprochés — supervision et assistant — lançaient deux `--apply`, et une insertion
    passait deux fois), et aucune pendant qu'une tâche Claude Code écrit dans le dépôt (`running_write_job`,
    la règle de `dev_claude_code`)."""
    from django.core.cache import cache

    from wama.accounts.permissions import is_admin_tier
    from wama.common.services.backend_proposals import outputs_dir
    if not is_admin_tier(user):
        return {'done': False, 'reason': "seul un administrateur applique une modification du code de WAMA"}
    out_file = outputs_dir() / Path(str(name)).name          # jamais un chemin hors d'outputs/
    if not out_file.is_file():
        return {'done': False, 'reason': f'sortie introuvable : {name}'}
    lock = f'wama:task_decision:{out_file.name}'
    if not cache.add(lock, 1, TASK_APPLY_TIMEOUT_S + 30):
        return {'done': False, 'retry': True, 'reason': "une décision sur cette proposition est déjà en cours"}
    try:
        return _decide_task_output(user, out_file, accept)
    finally:
        cache.delete(lock)


def _save_output(out_file: Path, data: dict) -> None:
    out_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def _decide_task_output(user, out_file: Path, accept: bool) -> dict:
    """`decide_task_output`, son verrou pris."""
    data = json.loads(out_file.read_text(encoding='utf-8'))
    if data.get('role') != 'task' or data.get('mode') != 'write':
        return {'done': False, 'reason': f"{out_file.name} n'est pas une proposition d'écriture du rôle task"}
    if data.get('status') != 'PENDING_HUMAN_VALIDATION':
        return {'done': False, 'reason': f"sortie {data.get('status')} : plus rien à décider"}
    who = getattr(user, 'username', '') or None
    if not accept:
        data.update(status='REJECTED', rejected_by=who)
        _save_output(out_file, data)
        return {'done': True}
    if running := running_write_job():
        return {'done': False, 'retry': True,
                'reason': f"une tâche Claude Code écrit dans le dépôt ({running.get('id')}) : "
                          "deux écritures se croiseraient — appliquer après sa fin"}
    try:
        run = _run_task_command('--apply', out_file)
    except subprocess.TimeoutExpired:
        # Plus rien à décider sur cette proposition : rejouée sur des fichiers à moitié écrits, une
        # insertion passerait deux fois (seconde relecture à neuf, 2026-12-25). `subprocess.run` a tué
        # la commande ; on relit le `git diff` et on relance le rôle. Sauf si elle est morte AVANT : la
        # commande marque la sortie `APPLYING` avant sa première écriture, rien n'est alors à rendre.
        data = json.loads(out_file.read_text(encoding='utf-8'))
        if data.get('status') == 'PENDING_HUMAN_VALIDATION':
            return {'done': False, 'retry': True, 'reason': f"application arrêtée après {TASK_APPLY_TIMEOUT_S} s, "
                                                            "avant toute écriture : la réessayer"}
        data.update(status='APPLY_INTERRUPTED', interrupted_for=who)
        _save_output(out_file, data)
        return {'done': False,
                'reason': f"application interrompue après {TASK_APPLY_TIMEOUT_S} s : {INTERRUPTED_ADVICE}"}
    said = _said(run)
    data = json.loads(out_file.read_text(encoding='utf-8'))
    if run.returncode != 0:
        if data.get('status') == 'APPLYING':
            # Les écritures avaient commencé (`run_task.apply_output`) : close, comme après le délai.
            data.update(status='APPLY_INTERRUPTED', interrupted_for=who)
            _save_output(out_file, data)
            said = (said + '\n' if said else '') + f"application interrompue en route : {INTERRUPTED_ADVICE}"
        return {'done': False, 'reason': said or (run.stderr or 'échec sans message')[-1500:]}
    verification = _verify_applied(user, data, out_file.name)
    data.update(applied_by=who, **({'verification': verification} if verification else {}))
    _save_output(out_file, data)
    written = [line.split(':', 1)[1].strip() for line in said.splitlines()
               if line.startswith('[task] écrit :')]
    return {'done': True, 'written': written, 'verification': verification,
            'note': _applied_note(verification)}


def _applied_note(verification: dict) -> str:
    """Ce que lit celui qui vient d'appliquer : si les tests sont PARTIS, partis en échec, ou absents —
    une seule phrase les disait toujours en cours (huitième relecture à neuf, 2026-12-26)."""
    if verification.get('job_id'):
        return ("rien n'est commité. Les tests nommés tournent en tâche de fond (leur fin est annoncée) : "
                "rouges, annuler (dev_undo_task) ou proposer une correction ; verts, le service qui sert "
                "ce code se relance (control_service) avant qu'un développeur ne commite")
    if verification.get('error'):
        return (f"rien n'est commité, et RIEN N'EST VÉRIFIÉ : {verification['error']}. Les lancer "
                "(dev_run_operation, operation=tests), ou annuler (dev_undo_task)")
    return ("rien n'est commité. Aucun test n'accompagne cette modification : la vérifier à l'usage, ou "
            "l'annuler (dev_undo_task)")


def _verify_applied(user, data: dict, name: str = '') -> dict:
    """Lance les tests que la proposition nomme, par le lanceur de WAMA, en tâche de fond — l'écriture
    PROUVÉE (décision de Fabien du 2026-12-26 : « ajouter systématiquement les tests nécessaires à
    s'assurer que rien ne casse »). Le lanceur joue d'abord les contrôles système de Django : une jumelle
    qui ne se charge plus s'y voit avant toute relance de service. Les labels suivent le motif de
    l'opération `tests` (`common/operations.py`), dont la commande est reprise ; `{job_id, labels}`, `{}` sans
    test nommé (une modification qui n'est pas du code), `{error}`."""
    from wama.common.operations import OPERATIONS
    from wama.common.services.dev_inspect import OPERATION_TOOL
    pattern = OPERATIONS['tests']['argument']['pattern']
    proposal = data.get('proposal') if isinstance(data.get('proposal'), dict) else {}
    labels = [str(label).strip() for label in proposal.get('tests') or []]
    labels = [label for label in labels if re.match(pattern, label)]
    if not labels:
        return {}
    try:
        started = start_job(user, OPERATION_TOOL + 'tests',
                            [sys.executable, str(base_dir() / 'manage.py'),
                             *(word for part in OPERATIONS['tests']['argv']
                               for word in (labels if part == '{argument}' else [part]))], proves=name)
    except (DevToolError, OSError) as e:
        return {'error': f"tests non lancés : {e}", 'labels': labels}
    return {'job_id': started['job_id'], 'labels': labels}


@tool_effect(WRITE)
def dev_undo_task(user, output: str, confirm: bool = False) -> dict:
    """ANNULE une proposition du rôle `task` déjà APPLIQUÉE, ou dont l'application a été interrompue : rend à chaque fichier le texte d'avant, si aucun n'a bougé depuis l'application (sinon rien n'est rendu, et la raison le dit). ADMIN. À proposer quand les tests lancés après l'application sont rouges, ou que l'utilisateur le demande.

    output : le nom du fichier de la proposition (wama-dev-ai/outputs/task_….json).
    confirm : l'accord EXPLICITE de l'utilisateur, que WAMA recueille — appeler sans.
    """
    from wama.accounts.permissions import is_admin_tier
    from wama.common.services.backend_proposals import outputs_dir
    if not is_admin_tier(user):
        return {'error': 'forbidden', 'detail': "Outil réservé aux administrateurs."}
    out_file = outputs_dir() / Path(str(output or '')).name
    if not out_file.is_file():
        raise DevToolError(f"proposition introuvable : {output!r}")
    if running := running_write_job():
        raise DevToolError(f"une tâche Claude Code écrit dans le dépôt ({running.get('id')}) : annuler après sa fin")
    if not confirm:
        # Le refus COMMUN d'un geste à confirmer (`tool_api._unconfirmed`), jamais une variante.
        from wama.tool_api import _unconfirmed
        return _unconfirmed("Annuler une modification du code de WAMA", output=out_file.name)
    from django.core.cache import cache
    lock = f'wama:task_decision:{out_file.name}'             # le verrou de `decide_task_output`
    if not cache.add(lock, 1, TASK_APPLY_TIMEOUT_S + 30):
        return {'done': False, 'reason': "une décision sur cette proposition est déjà en cours"}
    try:
        run = _run_task_command('--undo', out_file)
        said = _said(run)
        if run.returncode != 0:
            return {'done': False, 'reason': said or (run.stderr or 'échec sans message')[-1500:]}
        data = json.loads(out_file.read_text(encoding='utf-8'))
        data['undone_by'] = getattr(user, 'username', '') or None
        _save_output(out_file, data)
    except subprocess.TimeoutExpired:
        raise DevToolError(f"annulation interrompue après {TASK_APPLY_TIMEOUT_S} s : la relancer (elle "
                           "reprend où elle s'est arrêtée), ou relire le `git diff` des fichiers")
    finally:
        cache.delete(lock)
    return {'done': True, 'restored': [line.split(':', 1)[1].strip() for line in said.splitlines()
                                       if line.startswith('[task] rendu :')],
            'note': "le service qui sert ce code se relance (control_service) pour servir le texte d'avant"}


#: Les rôles lancés sur UN modèle du catalogue (`args.catalog`).
CATALOG_ROLES = ('model', 'backend')


def catalog_argument(value: str) -> dict:
    """La clé de catalogue qu'un rôle reçoit, EXACTE : `{key, note?, remaining?}`, ou un refus
    `{error, detail, candidates}`. Une clé écrite à peu près (le dépôt sans sa source, un nom) se
    résout quand UNE seule ligne installée lui correspond (`similar_model_keys`, la lecture de
    « clé introuvable » de l'installeur) ; sinon le refus nomme les candidates — jamais un choix
    fait à la place du demandeur. `remaining` : ce qui reste de la route du modèle."""
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.model_installer import similar_model_keys
    value = (value or '').strip()
    out = {'key': value}
    if not AIModel.objects.filter(model_key=value).exists():
        near = similar_model_keys(value, limit=6)
        installed = list(AIModel.objects.filter(model_key__in=near, is_proposed=False)
                         .values_list('model_key', flat=True))
        if len(installed) != 1:
            return {'error': 'unknown_model',
                    'detail': f"« {value} » n'est pas une clé du catalogue"
                              + (" : plusieurs lignes lui ressemblent" if len(installed) > 1 else
                                 " : aucune ligne installée ne lui ressemble"),
                    'candidates': installed or near,
                    'hint': "list_ai_models (ou plan_model_integration) rend la clé exacte ; une "
                            "PROPOSITION de la prospection s'installe d'abord (install_model)"}
        out = {'key': installed[0],
               'note': f"« {value} » lu comme la clé du catalogue « {installed[0]} »"}
    try:
        from wama.tool_api import plan_model_integration
        out['remaining'] = plan_model_integration(None, out['key']).get('remaining') or []
    except Exception:
        logger.debug("route de %s illisible au lancement d'un rôle", out['key'], exc_info=True)
    return out


def _sandbox_development_refusal(user, app: str):
    """Développer une app du bac à sable (la régénérer, revenir en arrière, écrire sa glu) : ses auteurs, qui la
    reçoit en collaboration, un administrateur (`accounts.app_access.can_develop`). Hors du bac à sable : None pour un
    développeur ; qui n'a que des apps partagées n'y touche rien."""
    from wama.accounts.app_access import can_develop, sandbox_owners
    if can_develop(user, app) or (app not in sandbox_owners() and _develops(user)):
        return None
    return {'error': 'forbidden',
            'detail': f"« {app} » : seuls ses auteurs, ceux à qui elle est partagée en collaboration et les "
                      "administrateurs la font évoluer. Partagée en modification, elle se change sur votre propre "
                      "version (action fork)."}


def _record_participation(user, app: str) -> None:
    from wama.accounts.app_access import record_participation
    record_participation(user, app)


def _develops(user) -> bool:
    from wama.accounts.permissions import is_developer
    return is_developer(user)


#: Ce qu'ouvre un PARTAGE d'app à qui n'est pas développeur (décision de Fabien, 2026-12-30 : « la surcharge des droits
#: sur le cas spécifique que le partage permet ») : faire évoluer CETTE app, ou sa propre version, et lire ce que ses
#: propres tâches rendent. Chaque outil juge l'app nommée ; aucun autre outil de développement.
SHARED_TOOLS = frozenset({'dev_sandbox', 'dev_run_role', 'dev_job_status', 'dev_list_jobs', 'dev_read_output'})


def may_use(user, name: str = '') -> bool:
    """`user` a-t-il cet outil de développement — ou, sans nom, au moins un ?"""
    if _develops(user):
        return True
    from wama.accounts.app_access import develops_by_share
    return (not name or name in SHARED_TOOLS) and develops_by_share(user)


@tool_effect(WRITE)
def dev_sandbox(user, action: str, app: str = '', target: str = '', manifest: str = '',
                confirm: bool = False) -> dict:
    """Bac à sable d'apps en tâche de fond : create, fork, substitute, revert, remove, list — l'app d'origine n'est jamais modifiée.

    create app=<app source> : jumelle <app>_NN dont le demandeur est le créateur. create
    manifest=<chemin> (sans app) : app NOUVELLE née DE ZÉRO d'un manifeste `app` — la sortie
    `*.manifest.json` du rôle app, ou un brouillon de manifests/app_drafts/ ; ses trous de glu se
    remplissent ensuite par le rôle codegen. substitute / revert app=<jumelle>
    target=<apps|urls|models|params|tasks|views|templates>. remove app=<jumelle>. fork app=<app
    partagée avec le demandeur en modification> : SA version de cette app, une seule par app ;
    substitute sur l'app partagée la fait naître puis change la version, jamais l'originale. Partagée
    en collaboration, l'app elle-même se change, avec son auteur. Après create, fork,
    revert ou remove, le serveur web se recharge pour servir le changement : control_service
    (service='web', action='restart'), un geste d'administrateur confirmé par l'utilisateur.
    remove (la jumelle, ses tables et ses données) et revert (ce qu'une cible a reçu) sont des
    DESTRUCTIONS : elles attendent l'accord de l'utilisateur.
    """
    from wama.accounts import app_access
    if action in ('create', 'list') and not _develops(user):
        return {'error': 'forbidden', 'detail': "Créer une app au bac à sable et en voir la liste reviennent aux "
                                                "développeurs ; une app partagée avec vous se change par fork ou substitute."}
    if action == 'substitute' and app and not app_access.can_develop(user, app) and app_access.can_fork(user, app):
        action = 'fork'                         # partagée en modification : sa version naît, et reçoit le changement
    if action == 'fork' and not app_access.can_fork(user, app):
        return {'error': 'forbidden', 'detail': f"« {app} » n'est pas partagée avec vous en modification."}
    owner = getattr(user, 'username', '') if action in ('create', 'fork') else ''
    if action in ('substitute', 'revert', 'remove') and app:
        if refused := _sandbox_development_refusal(user, app):
            return refused
    if action == 'remove' and app and not app_access.can_grant(user, app):
        return {'error': 'forbidden', 'detail': f"« {app} » : la retirer reste à son auteur et aux administrateurs."}
    if action in ('remove', 'revert') and not confirm:
        from wama.tool_api import _unconfirmed
        return _unconfirmed("Retirer la jumelle, ses tables et ses données" if action == 'remove'
                            else "Annuler ce que cette cible de la jumelle a reçu", app=app)
    job = start_job(user, f'sandbox:{action}',
                    sandbox_command(action, app, target, owner, manifest))
    if action in ('substitute', 'revert') and app:
        _record_participation(user, app)
    return job


@tool_effect(WRITE)
def dev_regen_check(user, app: str) -> dict:
    """Harnais de régénération d'une app (app_regen_check) en tâche de fond — refusé sur dev/main par sa propre garde."""
    return start_job(user, 'regen_check', regen_check_command(app))


# Recharger le serveur web n'est PAS un outil de développement (retiré le 2026-11-17) : toute relance
# passe par `tool_api.control_service` (service='web'), la route de la page Exploitation — un
# administrateur, une confirmation, l'ordre exécuté par la surveillance (`service_supervision`).
# L'ancien `dev_reload_web` en était un second chemin : ouvert aux développeurs contre la décision
# du 2026-11-11 (« uniquement pour l'admin »), sans confirmation, et par un `pkill -HUP -f` qui
# tuait aussi les workers de gunicorn — l'assistant a coupé sa propre réponse le 2026-11-17.


#: Préfixe du nom de tâche Claude Code (`claude_code` ou `claude_code:write`).
CLAUDE_CODE_TOOL = 'claude_code'
#: Délai d'une tâche Claude Code DÉTACHÉE (s) : sans spectateur qui attend, la borne de l'appel
#: synchrone (15 min) n'a plus de raison ; elle évite seulement un process orphelin éternel.
CLAUDE_CODE_JOB_TIMEOUT_S = 3600


def running_jobs() -> list:
    """Les fiches des tâches EN COURS, tous développeurs confondus, les plus récentes d'abord — LA
    lecture (2026-12-10) : une fiche sans code de retour dont le processus est encore le sien
    (`job_state`). Lue par la garde d'écriture, les routes menées (`dev_routes`) et l'état des lieux
    de la supervision ; une fiche illisible n'arrête pas les autres."""
    found = []
    for card in sorted(jobs_dir().glob('*.json'), reverse=True):
        if card.with_suffix('.rc').exists():
            continue
        try:
            state = job_state(card.stem, with_log=False)
        except (DevToolError, OSError):
            continue
        if state.get('status') == 'running':
            found.append(state)
    return found


def running_write_job():
    """La tâche Claude Code EN ÉCRITURE qui tourne en ce moment (sa fiche), ou None — le dépôt est
    un, deux écritures s'y croisent."""
    return next((state for state in running_jobs()
                 if state.get('tool') == CLAUDE_CODE_TOOL + ':write'), None)


@tool_effect(WRITE)
def dev_claude_code(user, task: str, write: bool = False, model: str = '',
                    confirm: bool = False) -> dict:
    """Confie une tâche de développement à Claude Code (abonnement du demandeur) en TÂCHE DE FOND : audit, explication, ou modification du dépôt avec write=true. Réponds aussitôt à l'utilisateur ; la réponse de Claude Code arrive dans le fil à la fin. Devant une PANNE, un administrateur la corrige SANS Claude Code : diagnostic par les outils d'inspection (dev_read_log, dev_search_code, dev_read_code, dev_db_query), puis dev_run_role role=task write=true. N'appelle cet outil en écriture que si l'utilisateur demande Claude Code, ou si la correction est refusée au rôle `task` (dev profond) et qu'il le veut — en disant ce que tu as trouvé : fichier, ligne, message du journal. Une MODIFICATION (write=true) demande l'accord explicite de l'utilisateur (confirm=true ensuite), et une seule tourne à la fois.

    task : la tâche en clair. write : autoriser la modification du dépôt (sinon lecture seule).
    model : un modèle déclaré de l'abonnement (opus, sonnet…) — vide = choix du CLI.
    confirm : avec write=true, l'accord EXPLICITE de l'utilisateur sur la tâche annoncée (décision
    de Fabien, 2026-11-16 : le 14/11, deux tâches en écriture lancées en 49 s sur le même sujet,
    sans accord, la première sur une prémisse fausse). Une demande « /<nom> » qu'il a écrite
    lui-même vaut accord.
    Une demande « /<nom> » (/reverif, /palier, /cloture, /conformite…) est un SKILL de Claude
    Code : la confier ICI telle quelle (task="/reverif …", write=true) — jamais la traduire en
    dev_sandbox, dev_regen_check ou un rôle. Claude Code lancé par WAMA ne commite ni ne pousse (git en
    lecture, décision de Fabien du 2026-12-26) : un skill qui commite (/palier, /cloture) s'arrête avant,
    et le dit.
    """
    from wama.common.services.claude_code import subscription_allowed

    if not subscription_allowed(user):
        return {'error': 'forbidden', 'detail': "Claude Code est réservé aux développeurs et "
                                                "administrateurs."}
    task = (task or '').strip()
    if not task:
        raise DevToolError("« task » vide : décrivez la tâche à confier à Claude Code.")
    # Ce qu'un rôle propose ne se corrige pas à la main (2026-11-07, intégration d'ACE-Step par
    # l'assistant) : le modèle a confié à Claude Code, en écriture, la « correction » de l'anatomie
    # dans le fichier d'`outputs/`. Une sortie `model` n'est qu'une trace (sa proposition vit au
    # magasin et ce fichier n'y retourne pas) ; une sortie `backend` EST la proposition, que
    # « Valider » écrirait telle quelle, contrôles du rôle contournés.
    if write and OUTPUTS_PATH in task:
        raise DevToolError(
            f"une sortie de rôle ({OUTPUTS_PATH}…) ne se corrige pas à la main : ce qu'un rôle "
            "propose se refait par le rôle (dev_run_role — le rôle `model` reprend sur le verdict "
            "de « Valider »), ou se rejette au model manager.")
    if write:
        # Une écriture à la fois : la seconde attend le RAPPORT de la première, qui peut la rendre
        # inutile (le 14/11, la première répondait « ce mécanisme existe déjà »).
        if running := running_write_job():
            return {'error': f"une tâche Claude Code en écriture tourne déjà ({running.get('id')}) : "
                             "deux écritures dans le même dépôt se croisent. Attendez sa fin "
                             "(annoncée dans ce fil), lisez son rapport (dev_read_report), puis "
                             "décidez s'il en faut une autre.",
                    'running_job': running.get('id')}
        if not confirm:
            # Le refus COMMUN d'un geste à confirmer (`tool_api._unconfirmed`), jamais une variante.
            from wama.tool_api import _unconfirmed
            return _unconfirmed("Modifier le dépôt par Claude Code", task=task[:300])
    return _start_claude_code(user, task, write=bool(write), model=model)


def _start_claude_code(user, task: str, *, write: bool, model: str = '') -> dict:
    """La tâche de fond Claude Code elle-même, les contrôles de `dev_claude_code` faits. Elle ne commite
    pas et ne pousse pas : git en lecture pour toute tâche que WAMA lance (`claude_code.prepare`)."""
    from wama.common.services.claude_code import (ClaudeCodeIndisponible, prepare,
                                                  subscription_allowed)
    if not subscription_allowed(user):
        return {'error': 'forbidden', 'detail': "Claude Code est réservé aux développeurs et "
                                                "administrateurs."}
    # La porte de confidentialité sur la tâche (`common/privacy/gate`). ⚠ En tâche de fond, la
    # réponse arrive au journal sans repasser par la porte : les pseudonymes y restent.
    from wama.common.privacy.gate import privacy_gate
    from wama.model_manager.services.cloud_models import CloudAccessRefused
    gate = privacy_gate(user, 'claude_code')
    shown_task = task
    if gate is not None:
        try:
            task = gate.outgoing_texts([task])[0]
        except CloudAccessRefused as refused:
            return {'error': str(refused)}
    try:
        prepared = prepare(task, ecriture=bool(write), user=user, model=model)
    except ClaudeCodeIndisponible as e:
        return {'error': str(e)}
    if 'error' in prepared:
        return {'error': prepared['error']}
    argv = ['timeout', str(CLAUDE_CODE_JOB_TIMEOUT_S), *prepared['argv']]
    # La fiche montre la tâche, pas les options du CLI ; le jeton reste dans `env`.
    shown = [f"write={bool(write)}", f"model={model or 'défaut'}", shown_task[:300]]
    return start_job(user, CLAUDE_CODE_TOOL + (':write' if write else ''), argv,
                     env=prepared['env'], shown=shown)


@tool_effect(READ)
def dev_job_status(user, job_id: str) -> dict:
    """État d'une tâche de développement : en cours, terminée, échouée ou interrompue ; fin du journal et propositions écrites."""
    state = job_state(job_id)
    if not _develops(user) and state.get('user') != user.get_username():
        raise DevToolError(f"tâche inconnue : {job_id}")
    if state.get('response'):
        # La réponse d'une tâche Claude Code tient lieu de journal (qui n'est que son JSON brut).
        state.pop('log_tail', None)
        state['response'] = cut_with_notice(state['response'], LOG_TAIL_CHARS, job_id)
    if _write_note(state):
        state['next_step'] = _write_note(state)
    if state.get('status') != 'running' and (route := integration_step(state.get('outputs'))):
        state['integration_route'] = route
    return state


#: Une tranche de rapport : ce qu'un modèle lit d'un tenant sans noyer son contexte.
REPORT_PAGE_CHARS = 6000


@tool_effect(READ)
def dev_read_report(user, job_id: str, offset: int = 0) -> dict:
    """Le RAPPORT ENTIER d'une tâche de développement terminée (la réponse de Claude Code), par tranches : `offset` = où reprendre, `next_offset` = la tranche suivante (null à la fin). À appeler quand un rapport est dit « tronqué » — ne jamais en écrire la suite soi-même."""
    state = job_state(job_id)
    report = state.get('response') or ''
    if not report:
        raise DevToolError(f"la tâche {job_id} n'a pas de rapport ({state.get('status')})")
    start = max(0, int(offset or 0))
    end = start + REPORT_PAGE_CHARS
    return {'job_id': job_id, 'status': state.get('status'), 'length': len(report),
            'offset': start, 'text': report[start:end],
            'next_offset': end if end < len(report) else None}


@tool_effect(READ)
def dev_list_jobs(user, limit: int = 20) -> dict:
    """Dernières tâches de développement lancées (tous développeurs ; les siennes seules pour qui ne l'est pas), la plus récente d'abord."""
    kept = max(1, min(int(limit or 20), 100))
    fiches = sorted(jobs_dir().glob('*.json'), reverse=True)
    if _develops(user):
        return {'jobs': [job_state(p.stem, with_log=False) for p in fiches[:kept]]}
    mine = []
    for card in fiches:
        try:
            owner = json.loads(card.read_text(encoding='utf-8')).get('user')
        except (OSError, ValueError):
            continue
        if owner == user.get_username():
            mine.append(job_state(card.stem, with_log=False))
        if len(mine) == kept:
            break
    return {'jobs': mine}


@tool_effect(READ)
def dev_read_output(user, path: str) -> dict:
    """Lit une proposition écrite par un rôle (fichier JSON de wama-dev-ai/outputs/) — lecture seule."""
    root = outputs_dir().resolve()
    candidate = (base_dir() / path).resolve() if '/' in path else (root / path).resolve()
    if root not in candidate.parents or candidate.suffix != '.json' or not candidate.is_file():
        raise DevToolError(f"proposition introuvable dans wama-dev-ai/outputs/ : {path!r}")
    relative = candidate.relative_to(base_dir()).as_posix()
    out = {'path': relative, 'content': json.loads(candidate.read_text(encoding='utf-8'))}
    if not _develops(user):
        from wama.accounts.app_access import can_develop
        app = out['content'].get('app') if isinstance(out['content'], dict) else ''
        if not can_develop(user, app or ''):
            raise DevToolError(f"proposition introuvable dans wama-dev-ai/outputs/ : {path!r}")
    if (decision := _validate_now(relative)) is not None:
        out['validate_now'] = decision
    if route := integration_step([relative]):
        out['integration_route'] = route
    return out


@tool_effect(READ)
def dev_read_skill(user, name: str = '') -> dict:
    """Les SKILLS de WAMA — ses procédures (diagnostiquer une réponse fausse : `diagnostic-assistant` ; revérifier : `reverif` ; prouver une garde : `contre-epreuve`…), ses compétences, ses consignes de rôle. Sans `name` : la LISTE (nom, famille, description sur laquelle on choisit). Avec `name` : le texte du skill. Lire celui qui s'applique AVANT d'agir. Un skill de développement est écrit pour un agent qui a le dépôt et le shell : en suivre la méthode avec tes outils : les tests se lancent par dev_run_operation (operation=tests), et un commit ne se fait jamais depuis WAMA — git y est en lecture, un développeur commite."""
    from wama.common.services import skills_catalog
    if not (name or '').strip():
        listed = skills_catalog.entries()
        return {'skills': [{'name': n, 'family': e['family_label'],
                            'chosen_by': e['selection'], 'description': e['description']}
                           for n, e in listed.items()],
                'count': len(listed)}
    found = skills_catalog.read_skill(name)
    if found is None:
        raise DevToolError(f"skill inconnu : {name!r} — appeler sans nom pour la liste")
    return found


def _model_of_output(relative: str) -> str:
    """La clé du MODÈLE qu'une sortie de rôle concerne — son manifeste `model`, ou le modèle dont
    elle écrit le backend — sinon ''."""
    try:
        content = json.loads((base_dir() / relative).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return ''
    manifest = content.get('manifest') or {}
    if manifest.get('manifest_kind') == 'model' and manifest.get('key'):
        return manifest['key']
    return content.get('model_key') or ''


def integration_step(outputs) -> dict:
    """`{clé du modèle: {next_step, human_gesture}}` — l'étape suivante de la route d'intégration
    (`tool_api.plan_model_integration`, la seule qui la dise) pour chaque modèle que des sorties
    de rôle concernent.

    Vécu le 2026-11-07 (ACE-Step par l'assistant) : l'outil de plan existait, l'assistant ne
    l'appelait pas — il improvisait l'étape suivante (corriger le fichier à la main, lancer
    l'`integrator`). La donnée porte désormais l'étape, là où l'assistant la lit : la fin de la
    tâche, son état, la lecture de sa sortie."""
    from wama.tool_api import plan_model_integration
    steps = {}
    for relative in outputs or ():
        key = _model_of_output(str(relative))
        if key and key not in steps:
            try:
                plan = plan_model_integration(None, key)
            except Exception:                    # une lecture ne tombe pas pour son annexe
                logger.debug('[dev_tools] étape de la route illisible pour %s', key, exc_info=True)
                continue
            steps[key] = {'next_step': plan.get('next_step'),
                          'human_gesture': plan.get('human_gesture'),
                          # Menée par WAMA : l'étape suivante n'est pas à lancer (2026-12-04).
                          **({'followed': True}
                             if (plan.get('followed') or {}).get('status') == 'active' else {})}
    return steps


def _validate_now(relative: str):
    """Ce que « Valider » dit À CET INSTANT de la proposition qu'une sortie a déposée au magasin
    (`proposals.plan`), ou None. Vécu le 2026-11-07 (ACE-Step) : l'assistant a lu
    `validation_errors: []` dans le fichier — le verdict du rôle, à son heure, sous des règles
    plus anciennes — et a demandé à l'administrateur de valider une anatomie que « Valider »
    refusait."""
    try:
        from wama.common.manifests import proposals
        obj = next((o for o in proposals.pending() if (o.source or {}).get('ref') == relative), None)
        if obj is None:
            return None
        refused = proposals.plan(obj)['errors']
    except Exception as e:                       # une lecture ne tombe pas pour son annexe
        return {'refused': None, 'note': f"verdict de « Valider » illisible : {e}"}
    return {'refused': refused,
            'note': ("« Valider » la REFUSERAIT : relancer le rôle, ou la rejeter" if refused else
                     "« Valider » l'accepterait : la décision revient à un administrateur")
                    + " — `validation_errors` du fichier est le verdict du rôle, à son heure"}


from wama.common.services.dev_inspect import (  # noqa: E402 — après DevToolError/base_dir
    dev_db_query, dev_db_schema, dev_git, dev_list_code, dev_list_operations, dev_read_code,
    dev_read_log, dev_run_operation, dev_search_code)

DEV_TOOLS = {fn.__name__: fn for fn in (dev_run_role, dev_sandbox, dev_regen_check,
                                         dev_claude_code, dev_job_status, dev_read_report,
                                         dev_list_jobs, dev_read_output, dev_read_skill, dev_undo_task,
                                         dev_db_query, dev_db_schema,
                                         dev_read_log, dev_read_code, dev_list_code,
                                         dev_search_code, dev_git, dev_list_operations,
                                         dev_run_operation)}

#: Outils d'inspection (`dev_inspect`) réservés aux ADMINISTRATEURS : ni annoncés ni appelables
#: par un développeur qui ne l'est pas — chacun double la garde dans son corps (`@admin_only`).
ADMIN_ONLY = frozenset({'dev_undo_task', 'dev_db_query', 'dev_db_schema', 'dev_read_log', 'dev_read_code',
                        'dev_list_code', 'dev_search_code', 'dev_git', 'dev_list_operations',
                        'dev_run_operation'})


# ── L'interface qu'attend `mcp_server` : lister, appeler ────────────────────────────────────

def tools_for(user) -> list:
    """Outils de développement visibles par `user` (`may_use`) — aucun pour qui n'est pas développeur et ne reçoit
    aucune app à modifier."""
    import mcp.types as types
    from wama.accounts.permissions import is_admin_tier
    from wama.tool_api import (SUB_AGENT_META, input_schema_for, marker_annotations,
                               opens_to_sub_agents)

    if not may_use(user):
        return []
    admin, developer = is_admin_tier(user), _develops(user)
    # La marque d'effet part comme au registre de l'assistant (`mcp_server.tools_for`) : les
    # annotations MCP, et en `_meta` ce qu'un sous-agent peut appeler — que le moteur de prod lit
    # par le protocole, sans importer ce module (T3, 2026-12-01).
    return [types.Tool(name=name, description=inspect.getdoc(fn) or '',
                       inputSchema=input_schema_for(fn),
                       annotations=types.ToolAnnotations(
                           **marker_annotations(getattr(fn, 'wama_effect', None))),
                       _meta={SUB_AGENT_META: opens_to_sub_agents(getattr(fn, 'wama_effect', None))})
            for name, fn in sorted(DEV_TOOLS.items())
            if (admin or name not in ADMIN_ONLY) and (developer or name in SHARED_TOOLS)]


def call(user, name: str, arguments) -> dict:
    """Un appel d'outil de développement — droits vérifiés ICI, à chaque appel."""
    from wama.accounts.permissions import is_admin_tier

    if not may_use(user, name):
        return {'error': 'forbidden',
                'detail': "Outils de développement réservés aux développeurs et administrateurs — et, pour une app "
                          "partagée avec vous en modification ou en collaboration, à ce qui la fait évoluer."}
    if name in ADMIN_ONLY and not is_admin_tier(user):
        return {'error': 'forbidden', 'detail': "Outil réservé aux administrateurs."}
    fn = DEV_TOOLS.get(name)
    if fn is None:
        return {'error': f"Outil inconnu : {name!r}. Disponibles : {', '.join(sorted(DEV_TOOLS))}"}
    params = inspect.signature(fn).parameters
    # Un objet écrit en texte JSON par le modèle se décode, comme à la porte des outils WAMA
    # (`tool_api.decode_structured_args` : la règle du schéma que la surface annonce).
    from wama.tool_api import decode_structured_args
    clean = {k: v for k, v in decode_structured_args(fn, dict(arguments or {})).items()
             if k in params and k != 'user'}
    # Qui lit la réponse n'est pas connu d'ici (un client externe, l'assistant d'un autre processus) : ce qui
    # est protégé ne s'y montre jamais (`services/protection_context`).
    from wama.common.services.protection_context import OUTSIDE, scope
    try:
        with scope(reader=OUTSIDE):
            return fn(user, **clean)
    except DevToolError as e:
        return {'error': str(e)}
    except TypeError as e:
        return {'error': f"Mauvais arguments pour {name!r} : {e}"}
