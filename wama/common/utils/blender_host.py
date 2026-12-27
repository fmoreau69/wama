"""Le Blender de WAMA — l'HÔTE qui exécute un script et ses extensions, sans écran.

Ce Blender est une librairie de la route (`manifests/libraries/blender.json`, voie vendor : l'archive
officielle à son empreinte), distincte du Blender d'une personne : celui-là se pilote par MCP
(`services/mcp_external`), et WAMA n'y installe rien.

Une EXTENSION de Blender est une librairie vendorisée comme une autre (MPFB : un dépôt à un commit) qui
requiert `blender`. Elle ne s'« installe » nulle part : chaque passage a son dossier de réglages JETABLE
(`BLENDER_USER_RESOURCES`), où l'extension est extraite de son clone. Deux passages simultanés ne
partagent donc rien, et un passage ne laisse rien derrière lui.

Un passage est CONFINÉ (2026-12-27, `program_scripts/confined_run.py`) : il ne voit que le système, Blender, son
script et son dossier, où il écrit ; ni les processus de WAMA, ni le réseau ; la mémoire et la place qu'il prend sont
bornées, et rien de lui ne survit. Ce qu'il doit lire se pose donc dans
`session.folder`, et ce qu'il produit se reprend par `session.take`, jamais en déplaçant son fichier.

Aucun Django ici hors `settings` : lu par les backends, dans tout processus.
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

logger = logging.getLogger(__name__)

#: Le moteur (`install.vendor.engine`) de la librairie qui porte le programme.
HOST_ENGINE = 'blender'
#: Le dépôt d'extensions local de Blender : le nom de paquet d'une extension en découle
#: (`bl_ext.user_default.<id>`).
LOCAL_REPOSITORY = 'user_default'
#: Fichier qui fait d'un dossier une extension de Blender (son `id` y est déclaré).
EXTENSION_MANIFEST = 'blender_manifest.toml'
#: Les SEULES variables du processus de WAMA que Blender reçoit (2026-12-27 ; la liste disait avant ce
#: qu'on RETIRAIT). L'environnement de WAMA porte ses secrets, et Blender ouvre des fichiers déposés par
#: n'importe qui ; il apporte aussi son propre Python, que `PYTHONPATH` détournerait.
KEPT_VARIABLES = ('PATH', 'HOME', 'USER', 'LANG', 'LC_ALL', 'TZ')
#: Ce que tout programme du système lit : ses bibliothèques, ses polices, et ce que le noyau dit de lui.
SYSTEM_PATHS = ('/usr', '/bin', '/sbin', '/lib', '/lib64', '/etc/ld.so.cache', '/etc/fonts', '/etc/localtime',
                '/etc/alternatives', '/proc/self', '/proc/cpuinfo', '/proc/meminfo', '/proc/stat',
                '/sys/devices/system', '/dev/urandom', '/dev/random')
#: Écrits sans conséquence.
SYSTEM_SINKS = ('/dev/null',)
#: Le compte rendu d'un script : quelques mesures.
RESULT_BYTES = 4 * 1024 ** 2
#: Le dossier d'un passage, et l'âge (secondes) auquel il ne sert plus à personne : un passage dure un quart d'heure.
FOLDER_PREFIX, ABANDONED_AFTER = 'wama-blender-', 86400
CONFINED = Path(__file__).resolve().parent.parent / 'program_scripts' / 'confined_run.py'
#: Activation des extensions AVEC leurs préférences : `--addons` charge le module sans les créer, et une
#: extension qui les lit à son enregistrement (MPFB) échoue (mesuré le 2026-12-26, Blender 5.3.1).
ENABLE = ('import addon_utils\n'
          'for name in {modules!r}:\n'
          '    if addon_utils.enable(name, default_set=True) is None:\n'
          "        raise RuntimeError('extension non activée : ' + name)")
#: Fin de la sortie de Blender rendue avec un échec.
SAID_CHARACTERS = 1500


class BlenderError(RuntimeError):
    """Le passage a échoué ; le message porte la fin de ce que Blender a dit."""


def extension_folder(engine: str) -> Path:
    """Le dossier de l'extension que porte la librairie vendorisée `engine` : celui, sous son
    `import_root`, qui contient `blender_manifest.toml`."""
    from wama.common.manifests.builtin.library import vendored_import_root
    root = vendored_import_root(engine)
    found = [root] if (root / EXTENSION_MANIFEST).is_file() else [
        path.parent for path in sorted(root.glob(f'*/{EXTENSION_MANIFEST}'))]
    if len(found) != 1:
        raise BlenderError(f"« {engine} » n'est pas une extension de Blender : {len(found)} "
                           f"{EXTENSION_MANIFEST} sous {root} (manage.py install_library {engine})")
    return found[0]


def extension_id(folder: Path) -> str:
    import tomllib
    return tomllib.loads((folder / EXTENSION_MANIFEST).read_text(encoding='utf-8'))['id']


def unpack_extension(source: Path, target: Path) -> None:
    """Pose l'extension `source` (un dossier de son clone) dans `target`, telle que son commit la porte.

    `git archive` et non un lien ni une copie : il ne lit que le paquet du dépôt. Sur `/mnt/d`, MPFB lié à
    son clone relisait ses 2 422 fichiers un à un et n'avait rien rendu au bout de trois minutes ; son
    extraction prend 0,4 s (mesuré le 2026-12-26). Un clone qui porte un correctif déclaré se copie : ce
    correctif n'est dans aucun commit."""
    git = ['git', '-C', str(source)]
    top = subprocess.run([*git, 'rev-parse', '--show-toplevel'], capture_output=True, text=True, timeout=60)
    if top.returncode != 0:
        raise BlenderError(f'{source} : {top.stderr.strip()[-SAID_CHARACTERS:]}')
    from wama.common.manifests.builtin.library import vendored_declaration
    if vendored_declaration(Path(top.stdout.strip()).name).get('patch'):
        shutil.copytree(source, target)
        return
    packed = target.with_suffix('.tar')
    done = subprocess.run([*git, 'archive', '--format=tar', f'--output={packed}', 'HEAD', '.'],
                          capture_output=True, text=True, timeout=300)
    if done.returncode != 0:
        raise BlenderError(f'{source} : {done.stderr.strip()[-SAID_CHARACTERS:]}')
    with tarfile.open(packed) as archive:
        archive.extractall(target, filter='data')
    packed.unlink()


class BlenderSession:
    """Un passage : le dossier jetable, les extensions extraites, puis `run`."""

    def __init__(self, folder: Path, extensions=()):
        self.folder = folder
        self.modules = []
        repository = folder / 'extensions' / LOCAL_REPOSITORY
        repository.mkdir(parents=True)
        for engine in extensions:
            source = extension_folder(engine)
            name = extension_id(source)
            unpack_extension(source, repository / name)
            self.modules.append(f'bl_ext.{LOCAL_REPOSITORY}.{name}')

    def extension_files(self, name: str) -> Path:
        """Le dossier où l'extension `name` lit et écrit ses fichiers à elle
        (`bpy.utils.extension_path_user`) — on y pose ses données avant `run`."""
        path = self.folder / 'extensions' / '.user' / LOCAL_REPOSITORY / name
        path.mkdir(parents=True, exist_ok=True)
        return path

    def take(self, name: str, target) -> None:
        """Reprend le fichier `name` qu'un passage a écrit dans son dossier et le pose à `target`. Un fichier
        ORDINAIRE seulement : WAMA lit tout le serveur, et suivrait le lien que Blender ne peut pas suivre."""
        with self._made(name) as made, open(target, 'wb') as kept:
            shutil.copyfileobj(made, kept, 1 << 20)

    def _made(self, name: str):
        path = self.folder / name
        try:
            handle = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        except OSError as exc:
            raise BlenderError(f"Blender n'a pas écrit {name}") from exc
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            os.close(handle)
            raise BlenderError(f"{name} n'est pas un fichier ordinaire")
        return os.fdopen(handle, 'rb')

    def run(self, script: Path, job: dict, timeout: int = 900) -> dict:
        """Exécute `script` avec `job` (JSON, chemin passé après `--`) et rend ce qu'il a écrit dans
        `job['result']`. Il ne voit que `self.folder` : un fichier d'ailleurs s'y pose avant, sa sortie s'y prend
        après. Un script qui lève, un délai dépassé ou un compte absent : `BlenderError`."""
        from wama.common.manifests.builtin.library import vendored_executable
        executable = vendored_executable(HOST_ENGINE)
        if executable is None:
            raise BlenderError("le Blender de WAMA n'est pas installé "
                               f"(manage.py install_library {HOST_ENGINE})")
        result = self.folder / 'result.json'
        request = self.folder / 'job.json'
        request.write_text(json.dumps({**job, 'result': str(result)}), encoding='utf-8')
        scratch = self.folder / 'tmp'
        scratch.mkdir(exist_ok=True)
        executable = executable.resolve()                        # un lien ne mène nulle part dans son monde
        opened = {'parent': os.getpid(), 'seconds': timeout + 30,
                  'read': [*SYSTEM_PATHS, str(executable.parent), str(script)],
                  'write': [str(self.folder), *SYSTEM_SINKS]}
        command = [sys.executable, '-I', '-S', str(CONFINED), json.dumps(opened), str(executable),
                   '--background', '--factory-startup', '--offline-mode', '--python-exit-code', '1']
        if self.modules:
            command += ['--python-expr', ENABLE.format(modules=self.modules)]
        command += ['--python', str(script), '--', str(request)]
        environment = {key: value for key, value in os.environ.items() if key.upper() in KEPT_VARIABLES}
        environment.update(BLENDER_USER_RESOURCES=str(self.folder), TMPDIR=str(scratch))
        result.unlink(missing_ok=True)
        with tempfile.TemporaryFile() as heard:                  # sur le disque : il peut parler sans fin
            try:
                done = subprocess.run(command, env=environment, cwd=self.folder, stdin=subprocess.DEVNULL,
                                      stdout=heard, stderr=subprocess.STDOUT, timeout=timeout)
            except subprocess.TimeoutExpired as exc:
                raise BlenderError(f"Blender n'a pas fini en {timeout} s") from exc
            if done.returncode != 0 or not os.path.lexists(result):
                heard.seek(max(0, heard.seek(0, os.SEEK_END) - 4 * SAID_CHARACTERS))
                said = heard.read().decode('utf-8', 'replace').strip()[-SAID_CHARACTERS:]
                raise BlenderError(f'Blender (code {done.returncode}) : {said}')
        with self._made(result.name) as made:
            try:
                said = json.loads(made.read(RESULT_BYTES))
            except (ValueError, RecursionError) as exc:
                raise BlenderError("le compte rendu de Blender est illisible") from exc
        if not isinstance(said, dict):
            raise BlenderError("le compte rendu de Blender est illisible")
        return said


def _drop(folder) -> None:
    """`rm`, et non `shutil.rmtree` : des dossiers imbriqués par milliers dépassent la pile de Python, et le passage
    laissait alors ses fichiers sur le disque (constaté le 2026-12-27). Ses droits d'abord : un dossier qu'on ne peut
    pas lire ne s'efface pas. Plusieurs fois : un processus qu'on vient d'arrêter peut écrire encore un instant."""
    for _ in range(20):
        subprocess.run(['chmod', '-R', 'u+rwX', '--', str(folder)], check=False, capture_output=True)
        subprocess.run(['rm', '-rf', '--', str(folder)], check=False, capture_output=True)
        if not os.path.lexists(folder):
            return
        time.sleep(0.25)
    logger.error('dossier de passage resté sur le disque : %s', folder)


def _drop_abandoned() -> None:
    """Retire les dossiers des passages dont le processus de WAMA a été TUÉ : lui seul les effaçait."""
    for folder in Path(tempfile.gettempdir()).glob(f'{FOLDER_PREFIX}*'):
        try:
            seen = folder.lstat()
            if stat.S_ISDIR(seen.st_mode) and seen.st_uid == os.getuid() \
                    and time.time() - seen.st_mtime > ABANDONED_AFTER:
                _drop(folder)
        except OSError:                                          # un autre passage vient de le retirer
            continue


@contextmanager
def blender_session(extensions=()):
    """Un passage dans le Blender de WAMA, ses réglages effacés à la sortie. `extensions` : les
    librairies vendorisées (leur moteur) à y activer."""
    _drop_abandoned()
    folder = os.path.realpath(tempfile.mkdtemp(prefix=FOLDER_PREFIX))
    try:
        yield BlenderSession(Path(folder), extensions)
    finally:
        _drop(folder)
