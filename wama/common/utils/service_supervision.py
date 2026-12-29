"""Ce qu'un processus Python dit à la surveillance des services (`scripts/worker_watchdog.sh`), et ce
qu'il lit de leur état.

Des drapeaux, dans `logs/`, le même canal que la pause de la surveillance
(`logs/worker_watchdog.pause`) : un fichier se lit depuis bash sans lancer Django et sans Redis.

  • `service_wanted.<service>` : un appelant a trouvé le service éteint. C'est ce qui relance un
    service À LA DEMANDE : sans demande, un service arrêté pour libérer la carte le reste ;
  • `service_stopped.<service>` : l'arrêt est VOULU (le gouverneur a demandé la carte). Sa relance ne
    compte pas dans le budget, qui sert à repérer ce qui meurt à répétition ;
  • `service_held.<service>` : un administrateur l'a arrêté. La surveillance l'arrête et le laisse
    arrêté, demande ou pas, jusqu'à un « Lancer » ou au prochain démarrage de WAMA ;
  • `service_launch.<service>` : un administrateur veut le lancer ou le relancer.

`<service>` : la clé du service au registre des sources (`external_sources.SOURCES`).

Le serveur web ne lance ni ne tue aucun processus : il dépose l'ordre, la surveillance l'exécute
avec les fonctions et l'environnement du démarrage (`scripts/wama_services.sh`). Sans surveillance
vivante, un ordre ne serait jamais exécuté : il est refusé, et la page le dit.

LES AUTRES PROCESSUS DE WAMA (2026-11-11, demande de Fabien : « relancer depuis WAMA tout ce qui
est relançable ») — sur le même canal, réservés à un administrateur :
  • un WORKER Celery (`WAMA_CELERY_WORKERS`) : `service_launch.<worker>` → la surveillance lui
    demande un arrêt À CHAUD (il finit sa tâche en cours) puis le relance, hors budget et sans
    rapport. `worker_seen.<worker>` : le signe de vie qu'elle pose quand elle le trouve en marche ;
    `beat_sent` : celui que le planning pose LUI-MÊME à chaque envoi (`note_beat_sent`) ;
  • le SERVEUR WEB (`web`) : `service_launch.web` → rechargement à chaud de gunicorn (`HUP` au
    maître) — ses workers relisent le code, le port reste ouvert ;
  • TOUT WAMA (`wama`) : `wama_restart` → la surveillance lance le script de démarrage DÉTACHÉ
    (`WAMA_START_SCRIPT`), qui l'arrête elle-même en route.
Ce qui exige les droits root (PostgreSQL, Apache, WSL, la machine) n'est PAS relançable d'ici : le
mot de passe système ne transite jamais par WAMA. Le geste qui COUPE (tout WAMA, un worker en pleine
tâche) demande le mot de passe WAMA de l'administrateur (`needs_password`, vérifié par la vue).
"""
import contextlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urlparse

from wama.common.file_cache import FileCache

#: Une surveillance muette depuis ce délai est tenue pour absente. Un passage peut durer : une
#: relance attend jusqu'à une minute, le rapport d'une mort lance Django.
WATCHDOG_SILENCE_S = 300

#: (connexion, lecture) de la sonde `/health`, relevée à chaque tour du poller de la page.
_HEALTH_TIMEOUT = (0.5, 1.5)

#: État d'un service → (libellé, tonalité du badge).
_STATES = {
    'ok': ('En marche', 'success'),
    'loading': ('Chargement', 'warning'),
    'busy': ('Occupé', 'info'),
    'stopping': ('Arrêt en cours', 'warning'),
    'restarting': ('Relance demandée', 'warning'),
    'starting': ('Démarrage demandé', 'warning'),
    'held': ('Arrêté à la main', 'secondary'),
    'on_demand': ('À la demande', 'secondary'),
    'down': ('Arrêté', 'danger'),
    # Le service d'un environnement lancé avec un Python qui n'est celui d'aucun environnement
    # déclaré : il répond, mais n'accepte aucun travail (`environment_service/service.py`). Un
    # état inconnu se lisait « En marche » (`_health`) — vert sur un service qui refuse tout.
    'misplaced': ('Mauvais environnement', 'danger'),
}

_WATCHDOG_REFUSALS = {
    'paused': "La surveillance est en pause (logs/worker_watchdog.pause) : aucun ordre n'est exécuté.",
    'absent': "La surveillance ne tourne pas : aucun ordre ne serait exécuté. Relancez WAMA.",
}


def _logs() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR) / 'logs'


def _flag(kind: str, service: str) -> Path:
    return _logs() / f'service_{kind}.{service}'


def _raise_flag(kind: str, service: str) -> None:
    try:
        _flag(kind, service).touch()
    except OSError:
        pass                        # le drapeau n'est qu'une demande : l'appelant a son repli


def ask_for_service(service: str) -> None:
    """Le service est éteint et quelqu'un en a besoin : la surveillance le relancera."""
    _raise_flag('wanted', service)


def note_stopped_on_purpose(service: str) -> None:
    """Le service s'arrête parce qu'on le lui demande, pas parce qu'il est tombé."""
    _raise_flag('stopped', service)


def _services_script() -> Path:
    """Le script qui déclare services et environnements (`scripts/wama_services.sh`)."""
    from django.conf import settings
    return Path(settings.BASE_DIR) / 'scripts' / 'wama_services.sh'


#: Le texte du script, relu seulement quand il change (`common.file_cache`) : la page des librairies
#: le lit pour chacune de ses lignes (`Library.targets`, `home_environment`). Son empreinte se
#: revérifie au plus toutes les 5 s (478 `stat` sur /mnt/d = 1,2 s pour une page, 2026-12-16) : on
#: ne modifie pas le script des services en attendant que la page d'après le voie.
_SCRIPT_TEXT = FileCache(recheck_after=5.0)


def _script_list(name: str) -> list:
    """Une liste que déclare `scripts/wama_services.sh` (`NOM="a b c"`) : sa seule déclaration. Une
    liste VIDE (`NOM=""`) en est une (`WAMA_SERVICE_ENVIRONMENTS` en mono-venv)."""
    text = _SCRIPT_TEXT.get(_services_script(), lambda path: path.read_text(encoding='utf-8'))
    return re.search(rf'^{name}="([^"]*)"', text, re.M).group(1).split()


def declared_services() -> list:
    """Les services que la surveillance connaît : la liste du script qui les lance, seule déclaration,
    puis le service de chaque environnement secondaire (`environment_services`, dérivés de
    `WAMA_ENVIRONMENTS` — la règle de `wama_environment_services`, côté bash)."""
    return _script_list('WAMA_SERVICES') + list(environment_services())


def declared_environments() -> dict:
    """Les ENVIRONNEMENTS d'exécution `{nom: dossier du venv}`, dans l'ordre déclaré — le premier est
    celui de référence (`WAMA_ENVIRONMENTS` du script, sa seule déclaration ; multi-venv, 2026-11-11).
    Le dossier est absolu, sous la racine du dépôt."""
    from django.conf import settings
    return {name: Path(settings.BASE_DIR) / folder
            for name, _, folder in (pair.partition(':') for pair in _script_list('WAMA_ENVIRONMENTS'))}


def reference_environment() -> str:
    """L'environnement de référence : celui des workers, du serveur web et des services sans autre."""
    return next(iter(declared_environments()))


def service_environment(service: str) -> str:
    """L'environnement dans lequel la surveillance lance `service` : celui dont il est le service
    (`environment_services`), sinon celui qu'il déclare (`WAMA_SERVICE_ENVIRONMENTS`), sinon celui
    de référence — la règle de `wama_service_environment`, côté Python."""
    own = environment_services().get(service)
    if own:
        return own
    pairs = dict(pair.partition(':')[::2] for pair in _script_list('WAMA_SERVICE_ENVIRONMENTS'))
    return pairs.get(service) or reference_environment()


#: Le SERVICE d'un environnement secondaire (multi-venv, marche 7 — décision A de Fabien du
#: 2026-11-11 : un service par environnement, le worker `gpu` reste le seul ordonnanceur). Sa clé
#: est ce préfixe suivi du nom de l'environnement ; son port, le port de base que déclare le script
#: (`WAMA_ENVIRONMENT_SERVICE_BASE_PORT`) plus le RANG de l'environnement dans `WAMA_ENVIRONMENTS`
#: (la route n'y fait qu'AJOUTER : un rang ne change pas). Rien d'autre ne le déclare : bash
#: (`wama_environment_services`) et Python lisent les mêmes lignes.
ENVIRONMENT_SERVICE_PREFIX = 'environment_'


def environment_services() -> dict:
    """`{clé du service: environnement}` des environnements SECONDAIRES qui ont un service : tous
    sauf celui de référence (les workers y tournent) et un venv à la disposition Windows (WAMA le
    lit seulement, `environment_action_refusal`)."""
    names = list(declared_environments())[1:]
    return {f'{ENVIRONMENT_SERVICE_PREFIX}{name}': name for name in names
            if environment_platform(name) != PLATFORM_WINDOWS}


def environment_service(environment: str) -> str:
    """La clé du service de `environment` ('' : il n'en a pas — la référence, un venv Windows, un
    nom inconnu)."""
    key = f'{ENVIRONMENT_SERVICE_PREFIX}{environment}'
    return key if environment_services().get(key) == environment else ''


def environment_service_port(environment: str) -> int:
    """Le port du service de `environment` : le port de base plus son rang déclaré. ValueError
    pour un nom inconnu."""
    base = int(_script_list('WAMA_ENVIRONMENT_SERVICE_BASE_PORT')[0])
    return base + list(declared_environments()).index(environment)


#: Plateformes d'un environnement, MESURÉES sur la disposition de son venv (2026-12-06) : un venv
#: créé sous Windows porte `Scripts/python.exe` et `Lib/site-packages`, un venv Linux
#: `bin/python` et `lib/python3.X/site-packages`.
PLATFORM_LINUX, PLATFORM_WINDOWS = 'linux', 'windows'


def environment_platform(environment: str) -> str:
    """`windows` pour un venv à la disposition Windows, `linux` sinon (le défaut d'un venv à
    construire : WAMA tourne sous Linux). KeyError pour un nom inconnu."""
    venv = declared_environments()[environment]
    windows = (venv / 'Scripts' / 'python.exe').exists() and not (venv / 'bin').exists()
    return PLATFORM_WINDOWS if windows else PLATFORM_LINUX


def environment_python(environment: str) -> Path:
    """Le Python d'un environnement déclaré (`<venv>/bin/python`, `<venv>/Scripts/python.exe` pour
    un venv Windows). KeyError pour un nom inconnu."""
    venv = declared_environments()[environment]
    if environment_platform(environment) == PLATFORM_WINDOWS:
        return venv / 'Scripts' / 'python.exe'
    return venv / 'bin' / 'python'


#: Posé à la racine d'un venv PENDANT sa construction par la route (`environment_builder`) et
#: retiré à sa réussite : un venv qui le porte n'est pas construit, et la route seule l'efface.
BUILDING_MARKER = '.wama_building'


#: Posé à la racine d'un venv CONSTRUIT pendant qu'une mise à jour y écrit, avec les versions d'avant
#: (`environment_builder._write_update`) : resté là sans que personne n'écrive, le venv est à moitié écrit.
UPDATE_MARKER = '.wama_updating'


def update_interrupted(environment: str) -> bool:
    """`environment` porte la marque d'une mise à jour. Que personne n'y écrive, elle a été tuée."""
    venv = declared_environments().get(environment)
    return bool(venv) and (venv / UPDATE_MARKER).exists()


def half_written(environment: str) -> bool:
    """La marque dit que l'écriture a COMMENCÉ (des versions à remettre) : aucun service n'y repart. Une
    marque illisible compte pour oui."""
    venv = declared_environments().get(environment)
    try:
        return bool(venv) and bool(json.loads((venv / UPDATE_MARKER).read_text(encoding='utf-8'))['before'])
    except FileNotFoundError:
        return False
    except Exception:  # noqa: BLE001 — dans le doute, le service attend la reprise
        return True


def interrupted_updates() -> list:
    """Les environnements qui portent la marque d'une mise à jour, en cours ou tuée."""
    return [environment for environment in declared_environments() if update_interrupted(environment)]


def environment_built(environment: str) -> bool:
    """Le venv de l'environnement existe (son Python est là) et sa construction est achevée — un
    environnement DÉCLARÉ peut attendre sa construction, ou s'y trouver. Un nom que rien ne déclare
    encore (une proposition qui attend « Valider ») n'est pas construit."""
    return (environment in declared_environments() and environment_python(environment).exists()
            and not (declared_environments()[environment] / BUILDING_MARKER).exists())


def environment_site_packages(environment: str):
    """Le dossier `site-packages` de l'environnement, où se lisent ses distributions installées
    (métadonnées, sans lancer son Python) — None s'il n'est pas construit."""
    venv = declared_environments()[environment]
    if environment_platform(environment) == PLATFORM_WINDOWS:
        found = [venv / 'Lib' / 'site-packages']
    else:
        found = sorted(venv.glob('lib/python3*/site-packages'))
    return next((p for p in found if p.is_dir()), None)


#: `(environnements déclarés, réponse)` de `process_environment` : le préfixe d'un processus ne change
#: pas, et la réponse se relit quand la déclaration change. Elle est demandée pour chaque modèle dont on
#: dérive l'environnement (`environment_runner.model_environment`), et chaque lecture coûte une
#: résolution de chemin par venv déclaré (lente sur `/mnt/d`).
_PROCESS_ENVIRONMENT = None


def process_environment() -> str:
    """L'environnement déclaré dans lequel tourne CE processus ('' s'il n'en est aucun)."""
    global _PROCESS_ENVIRONMENT
    import sys
    declared = declared_environments()
    stamp = tuple((name, str(venv)) for name, venv in declared.items())
    if _PROCESS_ENVIRONMENT is None or _PROCESS_ENVIRONMENT[0] != stamp:
        prefix = Path(sys.prefix).resolve()
        _PROCESS_ENVIRONMENT = (stamp, next((name for name, venv in declared.items()
                                             if venv.resolve() == prefix), ''))
    return _PROCESS_ENVIRONMENT[1]


def executing_environments() -> list:
    """Les environnements où un modèle peut S'EXÉCUTER, dans l'ordre où la dérivation les essaie
    (`environment_runner.model_environments`) : celui de RÉFÉRENCE d'abord (les workers y tournent —
    un modèle qu'il porte n'en sort jamais), puis chaque environnement secondaire CONSTRUIT qui a un
    service (`environment_services` : ni un venv Windows, que WAMA lit seulement, ni un environnement
    déclaré dont la construction n'est pas achevée). Rien n'est déclaré pour un modèle : son
    environnement se dérive de ce qu'il exige et de ce que chacun de ceux-ci porte."""
    reference = reference_environment()
    return [reference] + [environment for environment in environment_services().values()
                          if environment != reference and environment_built(environment)]


def run_in_environment(environment: str, code: str, args=(), timeout: int = 900, overlay: str = ''):
    """Lance `code` (`python -c`) avec le Python de `environment`, comme la surveillance lance un
    service (`start_wama_service`) : son venv dans VIRTUAL_ENV et en tête du PATH, depuis la racine du
    dépôt ; et, plus strict que le lanceur, sans PYTHONPATH ni PYTHONHOME hérités — un import qui ne
    tiendrait que par eux viendrait d'ailleurs que du venv. LA façon de faire tourner du code dans un
    autre environnement que le sien : la sonde de la construction (`environment_builder
    .probe_environment`) et la lecture de ce qu'exporte une librairie
    (`library_index.environment_exports`). `overlay` : un dossier de paquets lu AVANT le venv, le seul
    PYTHONPATH que ce lancement connaisse — l'essai d'une pile sans rien y écrire
    (`environment_builder.try_stack`). Rend le `subprocess.CompletedProcess` ; un lancement
    impossible (délai, Python absent) LÈVE."""
    import subprocess
    from django.conf import settings
    venv = declared_environments()[environment]
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    env.update(VIRTUAL_ENV=str(venv), PATH=f"{venv / 'bin'}{os.pathsep}{env.get('PATH', '')}")
    if overlay:
        env['PYTHONPATH'] = str(overlay)
    return subprocess.run([str(environment_python(environment)), '-c', code, *map(str, args)],
                          capture_output=True, text=True, timeout=timeout, env=env,
                          cwd=str(settings.BASE_DIR))


def environment_action_refusal(environment: str) -> str:
    """Pourquoi la route ne peut pas AGIR dans `environment` depuis ce processus — y lancer pip,
    simuler, rejouer les patches ('' : elle le peut). Un environnement Windows se LIT seulement
    (décision de Fabien du 2026-12-06 : sa gestion reste ouverte — plugins, Unreal) ; un
    environnement Linux ne s'exécute que d'un processus Linux ; un environnement déclaré doit
    d'abord être construit."""
    if environment not in declared_environments():
        return f"environnement inconnu « {environment} » (scripts/wama_services.sh, WAMA_ENVIRONMENTS)"
    if environment_platform(environment) == PLATFORM_WINDOWS:
        return (f"l'environnement « {environment} » est un venv Windows : WAMA le lit, il n'y "
                "installe ni n'y exécute rien (sa gestion reste à décider)")
    if os.name == 'nt':
        return f"l'environnement « {environment} » est un venv Linux : la route n'y agit que depuis WSL"
    if not environment_built(environment):
        return (f"l'environnement « {environment} » est déclaré mais pas encore construit "
                f"({declared_environments()[environment]})")
    return ''


#: Où la route range le venv d'un environnement qu'elle déclare — ignoré par git.
ENVIRONMENTS_FOLDER = 'venvs'

#: Le NOM d'un environnement : un identifiant en minuscules, au plus ce nombre de caractères — lu
#: par le manifeste (`install.environments`), par `add_environment` et par le nom qu'en propose la
#: route (`model_installer.new_environment_name`).
ENVIRONMENT_NAME_LENGTH = 32
ENVIRONMENT_NAME = re.compile(rf'[a-z][a-z0-9_]{{0,{ENVIRONMENT_NAME_LENGTH - 1}}}')


def add_environment(name: str, folder: str = '') -> bool:
    """AJOUTE l'environnement `name` à `WAMA_ENVIRONMENTS` (son venv : `folder`, sinon
    `venvs/<name>`) — la seule déclaration, que lisent bash et Python. Écrit par la route quand un
    administrateur VALIDE une librairie qui en a besoin (décision de Fabien, 2026-12-06). Rien
    n'est écrit pour un nom déjà déclaré (False). Le fichier est remplacé d'un coup, jamais
    réécrit sur place."""
    if not ENVIRONMENT_NAME.fullmatch(name or ''):
        raise ValueError(f"nom d'environnement invalide : {name!r}")
    if name in declared_environments():
        return False
    script = _services_script()
    source = script.read_text(encoding='utf-8')
    pairs = _script_list('WAMA_ENVIRONMENTS') + [f"{name}:{folder or f'{ENVIRONMENTS_FOLDER}/{name}'}"]
    updated = re.sub(r'^WAMA_ENVIRONMENTS="[^"]*"', f'WAMA_ENVIRONMENTS="{" ".join(pairs)}"',
                     source, count=1, flags=re.M)
    import shutil
    import tempfile
    # Un fichier temporaire PROPRE à cet appel, à côté du script (même disque : le remplacement
    # est atomique) — deux écritures simultanées ne partagent pas le même brouillon.
    handle, temporary = tempfile.mkstemp(prefix=f'.{script.name}.', dir=script.parent)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8', newline='\n') as out:
            out.write(updated)
        shutil.copymode(script, temporary)
        os.replace(temporary, script)
        _SCRIPT_TEXT.clear()      # relu tout de suite : le même ajout refait dans les 5 s s'écrivait deux fois
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
    return True


def services_at_start() -> list:
    """Ceux qui démarrent avec WAMA : la section des scripts `start_wama`, héritée de leur environnement."""
    return os.environ.get('WAMA_SERVICES_AT_START', '').split()


def watchdog_state() -> str:
    """`running`, `paused` ou `absent`, d'après le signe de vie que la surveillance écrit à chaque passage."""
    try:
        silence = time.time() - (_logs() / 'worker_watchdog.alive').stat().st_mtime
    except OSError:
        return 'absent'
    if silence > WATCHDOG_SILENCE_S:
        return 'absent'
    return 'paused' if (_logs() / 'worker_watchdog.pause').exists() else 'running'


def _health_answer(service: str) -> tuple:
    """`(état, au travail ?)` d'un service, lus de son `/health` — `_health` et `service_at_rest`."""
    import requests

    from wama.common.external_sources import base_url, proxies_for
    try:
        response = requests.get(f'{base_url(service)}/health', proxies=proxies_for(service),
                                timeout=_HEALTH_TIMEOUT)
    except requests.ConnectionError:
        return None, False
    except requests.RequestException:
        return 'busy', True
    if response.status_code != 200:
        return 'busy', True
    said = response.json()
    status = said.get('status')
    return (status if status in _STATES else 'ok'), bool(said.get('busy')) or status == 'busy'


def _health(service: str):
    """Ce que le service dit de lui : `ok`, `loading`, `stopping` ; `busy` s'il tient son port sans
    répondre à temps (un service en plein calcul) ; None s'il n'écoute pas."""
    return _health_answer(service)[0]


def _resolve_state(health, *, held: bool, launch: bool, wanted: bool, at_start: bool) -> str:
    if health:
        if held:
            return 'stopping'
        return 'restarting' if launch else health
    if launch or (wanted and not held):
        return 'starting'
    if held:
        return 'held'
    return 'down' if at_start else 'on_demand'


def _actions(state: str) -> list:
    if state in ('ok', 'loading', 'busy', 'misplaced'):
        return ['stop', 'restart']
    return ['start'] if state in ('held', 'on_demand', 'down') else []


def _describe(service: str, at_start: list) -> dict:
    from wama.common.external_sources import get
    source = get(service)                    # le service d'un environnement : sa source dérivée
    state = _resolve_state(_health(service), held=_flag('held', service).exists(),
                           launch=_flag('launch', service).exists(),
                           wanted=_flag('wanted', service).exists(), at_start=service in at_start)
    label, tone = _STATES[state]
    return {'key': service, 'label': source.label, 'usage': source.usage, 'when_off': source.when_off,
            'port': urlparse(source.base).port, 'state': state, 'state_label': label, 'tone': tone,
            'at_start': service in at_start, 'actions': _actions(state)}


def services_overview() -> dict:
    """L'état de chaque service, et de la surveillance qui exécute les ordres."""
    at_start = services_at_start()
    watchdog = watchdog_state()
    return {'watchdog': watchdog, 'watchdog_message': _WATCHDOG_REFUSALS.get(watchdog, ''),
            'services': [_describe(service, at_start) for service in declared_services()],
            'processes': processes_overview()}


#: Une reconfirmation du mot de passe vaut pour les gestes suivants de la même session, ce temps-là.
REAUTH_WINDOW_S = 300

#: Le serveur web et WAMA entier : deux clés de plus, à côté des services et des workers ; et le
#: GROUPE des workers, relancés d'un geste (2026-11-12 : serveur web + workers = deux clics).
WEB, WAMA, WORKERS = 'web', 'wama', 'workers'

#: Ce que redit l'ordre à l'administrateur, et ce qu'il coupe (la confirmation de la page).
_PROCESS_TEXTS = {
    WEB: ('Serveur web (gunicorn)', "Rechargement à chaud : ses processus relisent le code, les "
                                    "pages restent servies."),
    WAMA: ('WAMA entier', "Relance complète par le script de démarrage : toutes les pages se coupent "
                          "plusieurs minutes (mesuré le 2026-11-11 : environ 7 min avant que les "
                          "pages reviennent, les traitements reprennent ensuite), les traitements en "
                          "cours sont interrompus."),
    WORKERS: ('Tous les workers', "Chaque worker finit sa tâche en cours, puis redémarre avec le code "
                                  "du jour ; les tâches en file attendent. Le service d'un "
                                  "environnement à part finit de même, puis la prochaine tâche le "
                                  "redémarre."),
}

#: Un COMPAGNON (`WAMA_COMPANIONS` du script) qui n'est pas une source déclarée : libellé, et ce
#: que coupe sa relance. Un serveur MCP porte la clé de sa source (`external_sources`), où ces deux
#: textes se lisent déjà — comme pour un service (`_describe`).
_COMPANION_TEXTS = {
    'gateway_discord': ('Passerelle Discord', "Le bot se déconnecte quelques secondes ; une réponse en "
                                              "cours sur Discord est perdue."),
}


def _companion_texts(companion: str) -> tuple:
    """(libellé, ce que coupe son arrêt) : ceux de sa source déclarée, sinon `_COMPANION_TEXTS`."""
    from wama.common.external_sources import by_key
    source = by_key().get(companion)
    if source is not None:
        return source.label, source.when_off
    return _COMPANION_TEXTS.get(companion, (companion, ''))


def declared_companions() -> list:
    """La passerelle et les serveurs MCP que la surveillance sait relancer : la liste du script."""
    return _script_list('WAMA_COMPANIONS')


def _companion_state(companion: str) -> str:
    if _flag('launch', companion).exists():
        return 'restarting'
    try:
        seen = time.time() - (_logs() / f'companion_seen.{companion}').stat().st_mtime
    except OSError:
        return 'down'
    return 'ok' if seen <= WATCHDOG_SILENCE_S else 'down'


def declared_workers() -> list:
    """Les processus Celery que la surveillance connaît : la liste du script qui les lance."""
    return _script_list('WAMA_CELERY_WORKERS')


def _worker_busy(worker: str) -> bool:
    """Le worker exécute-t-il une tâche ? Sans réponse, on le tient pour OCCUPÉ : un worker gpu en
    pool solo ne répond pas pendant une tâche (`worker_watchdog.sh`, en-tête) — et c'est le cas qui
    coupe. `beat` n'exécute rien. La lecture de la flotte est celle de la réconciliation
    (`process_control.collect_worker_snapshot`), avec la même règle : une absence de réponse ne
    prouve rien."""
    if worker == 'beat':
        return False
    import socket

    from wama.common.utils.process_control import collect_worker_snapshot
    snapshot = collect_worker_snapshot(timeout=1.0)
    node = f'{worker}@{socket.gethostname()}'
    if not snapshot or node not in snapshot['workers']:
        return True
    return snapshot.get('busy', {}).get(node, 0) > 0


def needs_password(key: str, action: str) -> bool:
    """Le geste COUPE-t-il un travail en cours ? Alors l'administrateur redonne son mot de passe
    WAMA (recommandation retenue par Fabien, 2026-11-11) : relancer tout WAMA, ou un worker en pleine
    tâche. Recharger le serveur web, lancer ou arrêter un service : la confirmation habituelle."""
    if key == WAMA:
        return True
    if key == WORKERS:
        return action == 'restart' and any(_worker_busy(worker) for worker in declared_workers())
    return key in declared_workers() and action == 'restart' and _worker_busy(key)


#: Le planning envoie au moins une tâche par minute (`dispatch-scheduled-actions`) : muet depuis ce délai,
#: il ne lance plus rien, même si son processus vit (2026-12-28 : arrêté une heure sans que rien ne le
#: dise). La surveillance le relance au même délai (`wama_services.sh`, `beat_is_silent`).
BEAT_SILENCE_S = 600


def note_beat_sent() -> None:
    """Le planning vient d'envoyer une tâche (`wama/celery.py`, dans le seul processus de `beat`)."""
    try:
        (_logs() / 'beat_sent').touch()
    except OSError:
        pass


def beat_is_silent() -> bool:
    """Le planning n'envoie plus rien. Sans son signe (jamais posé), on ne conclut rien."""
    try:
        return time.time() - (_logs() / 'beat_sent').stat().st_mtime > BEAT_SILENCE_S
    except OSError:
        return False


def _worker_state(worker: str) -> str:
    # L'ordre déposé, puis l'arrêt à chaud que la surveillance a engagé (`service_stopped`).
    if _flag('launch', worker).exists() or _flag('stopped', worker).exists():
        return 'restarting'
    try:
        seen = time.time() - (_logs() / f'worker_seen.{worker}').stat().st_mtime
    except OSError:
        return 'down'
    if worker == 'beat' and beat_is_silent():
        return 'down'
    return 'ok' if seen <= WATCHDOG_SILENCE_S else 'down'


def processes_overview() -> list:
    """Les workers (un par un, et tous d'un geste), la passerelle et les serveurs MCP, le serveur
    web et WAMA entier — ce que la page offre de relancer."""
    rows = []
    for worker in declared_workers():
        state = _worker_state(worker)
        label, tone = _STATES[state]
        rows.append({'key': worker, 'label': f'Worker {worker}', 'kind': 'worker', 'state': state,
                     'state_label': label, 'tone': tone,
                     'actions': ['restart'] if state in ('ok', 'down') else []})
    if rows:
        waiting = [row for row in rows if row['actions']]
        state = 'ok' if waiting else 'restarting'
        label, when = _PROCESS_TEXTS[WORKERS]
        rows.append({'key': WORKERS, 'label': label, 'kind': WORKERS, 'when_off': when, 'state': state,
                     'state_label': _STATES[state][0], 'tone': _STATES[state][1],
                     'actions': ['restart'] if waiting else []})
    for companion in declared_companions():
        state = _companion_state(companion)
        label, when = _companion_texts(companion)
        rows.append({'key': companion, 'label': label, 'kind': 'companion', 'when_off': when,
                     'state': state, 'state_label': _STATES[state][0], 'tone': _STATES[state][1],
                     'actions': ['restart'] if state in ('ok', 'down') else []})
    for key in (WEB, WAMA):
        label, when = _PROCESS_TEXTS[key]
        restarting = (_logs() / 'wama_restart').exists() if key == WAMA else _flag('launch', key).exists()
        state = 'restarting' if restarting else 'ok'
        rows.append({'key': key, 'label': label, 'kind': key, 'when_off': when, 'state': state,
                     'state_label': _STATES[state][0], 'tone': _STATES[state][1],
                     'actions': [] if restarting else ['restart']})
    return rows


def control_process(key: str, action: str) -> tuple:
    """Dépose l'ordre de relancer un worker, le serveur web ou WAMA entier → (accepté ?, message).
    Seul `restart` existe : arrêter un worker laisserait sa file sans consommateur."""
    if action != 'restart':
        return False, f"Action inconnue : {action}."
    companions = declared_companions()
    if key not in declared_workers() and key not in companions and key not in (WEB, WAMA, WORKERS):
        return False, f"Processus inconnu : {key}."
    watchdog = watchdog_state()
    if watchdog != 'running':
        return False, _WATCHDOG_REFUSALS[watchdog]
    try:
        if key == WAMA:
            (_logs() / 'wama_restart').touch()
            return True, ("Relance de WAMA demandée : la page va se couper plusieurs minutes (mesuré "
                          "le 2026-11-11 : environ 7 min), puis revenir ; les traitements reprennent "
                          "ensuite.")
        if key == WORKERS:
            for worker in declared_workers():
                _flag('launch', worker).touch()
            # Le service d'un environnement à part exécute la glu comme un worker : il garderait le code
            # d'avant (2026-12-28). La surveillance attend qu'il soit au repos (`service_renew`).
            for service in environment_services():
                _flag('renew', service).touch()
            return True, ("Relance de tous les workers demandée — chacun finit sa tâche en cours "
                          "avant de redémarrer.")
        _flag('launch', key).touch()
    except OSError as exc:
        return False, f"{key} : ordre non déposé ({exc})."
    if key == WEB:
        return True, "Rechargement du serveur web demandé : les pages restent servies."
    if key in companions:
        return True, f"{_companion_texts(key)[0]} : relance demandée."
    return True, f"Worker {key} : relance demandée — il finit sa tâche en cours avant de redémarrer."


def control_service(service: str, action: str) -> tuple:
    """L'ordre `start`, `stop` ou `restart` d'une PERSONNE (ou d'un appelant) → (accepté ?, message à
    montrer). Refusé au service d'un environnement qui s'écrit : la route l'a arrêté pour cela, et le
    relance elle-même."""
    environment = environment_services().get(service)
    if environment:
        from wama.model_manager.services.environment_builder import in_writing
        if in_writing(environment):
            return False, (f"L'environnement « {environment} » est en cours d'écriture : son service "
                           "revient de lui-même à la fin.")
    return place_order(service, action)


def place_order(service: str, action: str) -> tuple:
    """Dépose l'ordre `start`, `stop` ou `restart` → (accepté ?, message à montrer)."""
    from wama.common.external_sources import get
    if service not in declared_services():
        return False, f"Service inconnu : {service}."
    if action not in ('start', 'stop', 'restart'):
        return False, f"Action inconnue : {action}."
    watchdog = watchdog_state()
    if watchdog != 'running':
        return False, _WATCHDOG_REFUSALS[watchdog]
    name = get(service).label
    held, launch = _flag('held', service), _flag('launch', service)
    try:
        if action == 'stop':
            launch.unlink(missing_ok=True)
            held.touch()
            return True, f"{name} : arrêt demandé."
        held.unlink(missing_ok=True)
        if action == 'start' and _health(service):
            return True, f"{name} est déjà en marche."
        launch.touch()
    except OSError as exc:
        return False, f"{name} : ordre non déposé ({exc})."
    return True, f"{name} : {'relance' if action == 'restart' else 'démarrage'} demandé."


def service_asked(service: str) -> bool:
    """Ce service tourne, ou quelqu'un l'attend — et aucun administrateur ne l'a arrêté."""
    return bool(service) and not _flag('held', service).exists() and (
        _health(service) is not None or _flag('wanted', service).exists() or _flag('launch', service).exists())


def service_state(service: str) -> dict:
    """L'état où `service_at_rest` rendra ce service : `{held, asked}` ({} sans service)."""
    return {'held': _flag('held', service).exists(), 'asked': service_asked(service)} if service else {}


def start_again(service: str, say=None) -> None:
    """Relance un service que la route avait arrêté. « restart », pas « start » : un arrêt trop lent répond
    encore, et « déjà en marche » le laisserait s'éteindre sans personne pour le relancer. La surveillance
    absente, l'ordre l'attend."""
    accepted, message = place_order(service, 'restart')
    if not accepted:
        _flag('held', service).unlink(missing_ok=True)
        _raise_flag('launch', service)
        if say:
            say(f"⚠ le service « {service} » n'est pas encore relancé : {message}")


#: Entre deux lectures d'un service qu'on met au repos, et le temps laissé à son arrêt (secondes).
REST_POLL_S = 5
REST_STOP_S = 180
#: Le temps laissé au travail en cours d'un service avant de renoncer à le mettre au repos.
REST_DRAIN_S = 1800


@contextlib.contextmanager
def service_at_rest(service: str, say=None, before=None):
    """Le service ARRÊTÉ le temps d'un bloc, puis relancé — pour écrire dans le venv qu'il exécute
    (`environment_builder.update_environment`) : il garde en mémoire les librairies d'avant, et réécrire
    un module compilé sous un processus qui le tient casse les processus neufs (2026-12-02).

    Son travail en cours FINIT d'abord (au plus `REST_DRAIN_S`) : au repos veut dire deux lectures de
    suite sans travail, un envoi pouvant croiser la première — c'est à l'appelant de n'en plus laisser
    partir (le verrou que lit `environment_runner.run_glue`). Les ordres sont ceux de la supervision
    (`place_order`). Un service qui n'écoute pas est TENU aussi : il démarre peut-être, ou la
    surveillance allait le relancer. À la fin, chacun retrouve son état : relancé s'il tournait ou s'il
    était demandé, laissé éteint sinon, et un arrêt voulu par un administrateur le reste — sauf si son
    environnement est à moitié écrit (`half_written`) : il reste arrêté, sa reprise le rendra.
    `before` : l'état d'avant (`service_state`), quand il a été lu plus tôt — la reprise d'une mise à jour
    tuée trouve l'arrêt posé par la route, et le prendrait pour celui d'un administrateur. `RuntimeError`
    quand il ne peut pas être mis au repos : rien n'a été écrit. Rend vrai s'il tournait."""
    if not service:
        yield False
        return
    held, wanted = _flag('held', service), _flag('wanted', service)
    before, running = before or service_state(service), _health(service) is not None
    # Ni processus ni surveillance : personne ne le lancera pendant le bloc.
    stopping = running or watchdog_state() == 'running'
    deadline, idle = time.monotonic() + REST_DRAIN_S, 0
    while running and idle < 2:
        idle = 0 if _health_answer(service)[1] else idle + 1
        if idle == 2:
            break
        if time.monotonic() > deadline:
            raise RuntimeError(f"le service « {service} » travaille encore : redemander quand il sera libre")
        if say and not idle:
            say(f"le service « {service} » finit son travail en cours…")
        time.sleep(REST_POLL_S)
    if stopping:
        accepted, message = place_order(service, 'stop')
        if not accepted:
            raise RuntimeError(f"le service « {service} » n'a pas pu être arrêté : {message}")
    try:
        # La surveillance efface `wanted` quand elle passe sur un service arrêté : c'est le signe que
        # son processus, écoutant ou non, a été arrêté.
        if stopping:
            _raise_flag('wanted', service)
        deadline = time.monotonic() + REST_STOP_S
        while stopping and (_health(service) is not None or wanted.exists()):
            if time.monotonic() > deadline:
                raise RuntimeError(f"le service « {service} » ne s'arrête pas")
            time.sleep(REST_POLL_S)
        yield running
    finally:
        if half_written(environment_services().get(service)):
            _raise_flag('held', service)
            wanted.unlink(missing_ok=True)
        elif before['asked']:
            start_again(service, say)
        else:
            wanted.unlink(missing_ok=True)
            if not before['held']:
                held.unlink(missing_ok=True)
