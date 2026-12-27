"""Lance un programme SEUL au monde : ses dossiers, ses processus, et rien d'autre du serveur (noyau Linux).

Un programme qui lit des fichiers déposés par n'importe qui a des lecteurs qu'on ne relit pas tous : le
2026-12-27, le nom d'une image dans un GLB faisait écrire Blender où le déposant voulait. Ici c'est le noyau
qui refuse, quel que soit le lecteur en défaut.

    python -I -S confined_run.py '{"read": [...], "write": [...], "parent": 123, "seconds": 900}' programme argument…

`read` : dossiers ou fichiers lus et exécutés. `write` : dossiers lus et écrits, sans lien symbolique : celui qui
reprend la sortie le suivrait. `parent` : qui le lance ; `seconds` : ce que le passage peut durer. Deux barrières, pour
que le défaut de l'une ne donne ni un fichier ni un processus de WAMA :

1. des ESPACES DE NOMS à lui (`isolate`) : une racine où seuls ces chemins existent, les lus en lecture seule ; ses
   processus seulement, tous arrêtés avec lui ; ni réseau, ni mémoire partagée du serveur ;
2. Landlock et seccomp (`confine`) : les mêmes dossiers redits au noyau, et les appels dont il n'a pas besoin fermés.

Le premier processus de cet espace SURVEILLE le passage (`watch`) : mémoire, place sur le disque, nombre de
fichiers. Le programme ne peut se défaire de rien de cela, et il s'arrête avec qui l'a lancé.
Un noyau (avant 6.12), une machine (hors x86-64) ou un réglage du système qui n'offre pas tout cela : RIEN n'est
lancé. Tourne sans WAMA ni bibliothèque : `-I -S` le garde hors de tout environnement.
"""
import ctypes
import json
import os
import resource
import signal
import stat
import struct
import sys
import time

CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446          # les mêmes sur toute architecture
NO_NEW_PRIVILEGES = 38
#: Droits sur les fichiers, dans l'ordre du noyau (`linux/landlock.h`).
RIGHTS = ('execute', 'write_file', 'read_file', 'read_dir', 'remove_dir', 'remove_file', 'make_char', 'make_dir',
          'make_reg', 'make_sock', 'make_fifo', 'make_block', 'make_sym', 'refer', 'truncate', 'ioctl_dev')
#: Avant elle, les processus d'à côté recevaient encore des signaux.
FIRST_VERSION = 6
READ = ('execute', 'read_file', 'read_dir')
#: Ni périphérique, ni prise, ni lien : un dossier de travail n'en a pas besoin.
WRITE = ('write_file', 'read_file', 'read_dir', 'remove_dir', 'remove_file', 'make_dir', 'make_reg', 'refer',
         'truncate')
#: Seuls droits qu'un FICHIER accepte : les autres sont ceux d'un dossier.
OF_A_FILE = ('execute', 'write_file', 'read_file', 'truncate', 'ioctl_dev')
#: Au-delà, le passage est arrêté. Un fichier ; tout ce qu'il garde sur le disque (octets, fichiers), effacé mais ouvert
#: compris ; la mémoire et les processus de tous ensemble ; ce qui doit rester libre sur le disque et en mémoire.
FILE_BYTES = 4 * 1024 ** 3
FOLDER_BYTES, FOLDER_ENTRIES = 12 * 1024 ** 3, 50_000
MEMORY_BYTES = 20 * 1024 ** 3
PROCESSES = 1024                                                 # les fils d'exécution comptent
FREE_BYTES = 2 * 1024 ** 3
FREE_MEMORY = 1024 ** 3
OPEN_FILES = 1024                                                # une prise ou un tube ouvert garde de la mémoire aussi
MAPPINGS = 300_000                                               # lues à chaque contrôle : au-delà, il n'en finirait plus

#: Appels refusés sur x86-64 : ouvrir une prise (par `io_uring` aussi) ; changer les droits, le propriétaire, les
#: dates ou les attributs d'un fichier, ce que Landlock laisse faire ; garder de la mémoire hors des processus ;
#: les parties du noyau qu'aucun lecteur de fichiers n'emploie.
CLOSED_CALLS = {
    'socket': 41, 'socketpair': 53, 'io_uring_setup': 425, 'chmod': 90, 'fchmodat': 268, 'fchmodat2': 452, 'chown': 92, 'lchown': 94,
    'fchownat': 260, 'utime': 132, 'utimes': 235, 'futimesat': 261, 'utimensat': 280, 'setxattr': 188,
    'lsetxattr': 189, 'removexattr': 197, 'lremovexattr': 198, 'setxattrat': 463, 'removexattrat': 466,
    'fchmod': 91, 'fchown': 93, 'fsetxattr': 190, 'fremovexattr': 199, 'file_setattr': 469, 'open_tree_attr': 467,
    'memfd_create': 319, 'memfd_secret': 447, 'shmget': 29, 'semget': 64, 'msgget': 68, 'mq_open': 240,
    'unshare': 272, 'setns': 308, 'mount': 165, 'fsopen': 430, 'open_tree': 428, 'pivot_root': 155, 'chroot': 161,
    'ptrace': 101, 'bpf': 321, 'perf_event_open': 298, 'userfaultfd': 323, 'add_key': 248, 'request_key': 249,
    'keyctl': 250, 'syslog': 103, 'inotify_add_watch': 254, 'fanotify_init': 300,
    'setpriority': 141, 'sched_setparam': 142, 'sched_setscheduler': 144, 'sched_setaffinity': 203,
    'sched_setattr': 314, 'ioprio_set': 251}
#: Bornes d'un processus : les siennes (numéro 0) seulement, celles d'un autre l'arrêteraient.
LIMITS_CALL = 302
X86_64, OTHER_CALL_TABLE = 0xC000003E, 0x40000000
SET_SECCOMP, FILTER_MODE = 22, 2
LOAD, EQUAL, AT_LEAST, ANSWER = 0x20, 0x15, 0x35, 0x06          # instructions du filtre (`linux/bpf_common.h`)
ALLOWED, REFUSED, KILLED = 0x7FFF0000, 0x00050000 | 13, 0x80000000                      # 13 : EACCES

#: Montages (`linux/mount.h`).
BIND, RECURSIVE, PRIVATE, DETACHED = 4096, 16384, 1 << 18, 2
NO_SUID, NO_DEVICE = 2, 4
MOUNT_SETATTR, PIVOT_ROOT, ALL_BELOW = 442, 155, 0x8000
DIES_WITH_PARENT = 1

libc = ctypes.CDLL(None, use_errno=True)


def call(number, *arguments, what='Landlock'):
    done = libc.syscall(ctypes.c_long(number), *arguments)
    if done < 0:
        raise OSError(ctypes.get_errno(), f'{what} : ' + os.strerror(ctypes.get_errno()))
    return done


def mount(source, target, kind=None, flags=0):
    if libc.mount(source.encode(), target.encode(), kind, ctypes.c_ulong(flags), None) != 0:
        raise OSError(ctypes.get_errno(), f'montage de {target} : ' + os.strerror(ctypes.get_errno()))


def restrict(target, flags):
    """Ajoute `flags` (`MOUNT_ATTR_*`) au montage `target` et à tout ce qui est monté dessous."""
    wanted = struct.pack('<QQQQ', flags, 0, 0, 0)
    call(MOUNT_SETATTR, ctypes.c_int(-100), target.encode(), ctypes.c_uint(ALL_BELOW), wanted,
         ctypes.c_size_t(len(wanted)), what=target)


def pivot(new, old):
    call(PIVOT_ROOT, new.encode(), old.encode(), what='pivot_root')


def die_with_parent():
    if libc.prctl(DIES_WITH_PARENT, signal.SIGKILL, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'prctl')


def isolate(read, write, parent):
    """Passe dans des espaces de noms neufs. Rend la main au PREMIER processus de cet espace, dont la fin arrête
    tous les autres ; celui qui l'a appelé attend cette fin et sort avec le même code."""
    here, user, group = os.getcwd(), os.getuid(), os.getgid()
    shown = [(path, os.path.realpath(path)) for path in [*read, *write] if path.split('/')[1:2] != ['proc']]
    os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWPID | os.CLONE_NEWNS | os.CLONE_NEWNET | os.CLONE_NEWIPC
               | os.CLONE_NEWUTS)
    for name, said in (('setgroups', 'deny'), ('uid_map', f'{user or 65534} {user} 1'),
                       ('gid_map', f'{group or 65534} {group} 1')):
        with open(f'/proc/self/{name}', 'w') as handle:
            handle.write(said)
    die_with_parent()                                            # après `unshare`, qui l'oublierait
    if os.getppid() != parent:                                   # mort avant qu'on le surveille
        os._exit(1)
    first = os.fork()
    if first:
        os._exit(exit_code(os.waitpid(first, 0)[1]))
    die_with_parent()
    os.setsid()                                                  # un signal « à tout le groupe » viserait WAMA

    mount('none', '/', flags=RECURSIVE | PRIVATE)
    mount('tmpfs', '/tmp', b'tmpfs', NO_SUID | NO_DEVICE)
    os.mkdir('/tmp/new')
    os.mkdir('/tmp/old')
    mount('/tmp/new', '/tmp/new', flags=BIND)                    # une racine doit être un montage
    pivot('/tmp', '/tmp/old')
    os.chdir('/')
    for path, real in shown:
        source, target = '/old' + real, '/new' + path
        if not os.path.lexists(source):                          # `/lib64` n'est pas partout
            continue
        if not os.path.lexists(target):
            os.makedirs(target if os.path.isdir(source) else os.path.dirname(target), exist_ok=True)
            if not os.path.isdir(source):
                open(target, 'w').close()
        mount(source, target, flags=BIND | RECURSIVE)
        device = not os.path.isdir(source) and not os.path.isfile(source)
        restrict(target, NO_SUID | (0 if device else NO_DEVICE) | (0 if path in write else 1))
    os.makedirs('/new/proc', exist_ok=True)
    mount('proc', '/new/proc', b'proc', NO_SUID | NO_DEVICE)
    with open('/new/proc/sys/user/max_user_namespaces', 'w') as handle:
        handle.write('0')                                        # aucun autre espace de noms depuis celui-ci
    restrict('/new/proc', 1)
    if libc.umount2(b'/old', DETACHED) != 0:
        raise OSError(ctypes.get_errno(), 'umount')
    os.chdir('/new')
    pivot('.', '.')
    if libc.umount2(b'.', DETACHED) != 0:
        raise OSError(ctypes.get_errno(), 'umount')
    # La racine seule : les dossiers à écrire sont des montages à part.
    wanted = struct.pack('<QQQQ', 1, 0, 0, 0)
    call(MOUNT_SETATTR, ctypes.c_int(-100), b'/', ctypes.c_uint(0), wanted, ctypes.c_size_t(len(wanted)), what='/')
    os.chdir(here)


def exit_code(status):
    code = os.waitstatus_to_exitcode(status)
    return code if code >= 0 else 128 - code


def kept_by(folder):
    """`(octets, fichiers)` d'un dossier. Ce qu'on ne peut pas compter (un chemin sans fin) compte pour trop."""
    size, entries, waiting = 0, 0, [folder]
    while waiting and entries <= FOLDER_ENTRIES:
        try:
            with os.scandir(waiting.pop()) as found:
                for entry in found:
                    entries += 1
                    if entries > FOLDER_ENTRIES:
                        break
                    if entry.is_dir(follow_symlinks=False):
                        waiting.append(entry.path)
                    else:
                        size += entry.stat(follow_symlinks=False).st_blocks * 512
        except FileNotFoundError:                                # effacé pendant qu'on compte
            continue
        except OSError:
            return size, FOLDER_ENTRIES + 1
    return size, entries


def held_by_all(hidden):
    """`(mémoire, disque)` que tiennent les processus : leurs pages, et ce qui n'a plus de NOM nulle part (un fichier
    effacé mais ouvert, une mémoire partagée entre eux), compté une fois. `hidden` : ceux qui n'ont pas pu être lus au
    contrôle d'avant ; un processus qui finit refuse un instant, un second refus est voulu."""
    memory, shared, erased, lines = 0, {}, {}, 0
    before = set(hidden)
    hidden.clear()
    for name in os.listdir('/proc'):
        if not name.isdigit() or name == '1':
            continue
        try:
            with open(f'/proc/{name}/status') as handle:
                said = dict(line.split(':', 1) for line in handle if ':' in line)
            memory += sum(int(said.get(key, '0').split()[0]) * 1024 for key in ('RssAnon', 'VmSwap'))
            with open(f'/proc/{name}/maps') as handle:
                for line in handle:
                    lines += 1
                    if lines > MAPPINGS:
                        return MEMORY_BYTES + 1, 0
                    if line.endswith(' (deleted)\n'):
                        span, _rights, offset, device, inode = line.split(None, 5)[:5]
                        start, end = (int(bound, 16) for bound in span.split('-'))
                        kept = shared if '/dev/zero' in line else erased
                        key = (device, inode)
                        kept[key] = max(kept.get(key, 0), int(offset, 16) + end - start)
            for number in os.listdir(f'/proc/{name}/fd'):
                seen = os.stat(f'/proc/{name}/fd/{number}')
                if stat.S_ISREG(seen.st_mode) and not seen.st_nlink:
                    device = f'{os.major(seen.st_dev):02x}:{os.minor(seen.st_dev):02x}'
                    erased[device, str(seen.st_ino)] = seen.st_blocks * 512
        except PermissionError:
            hidden.add(name)
            if name in before:
                return MEMORY_BYTES + 1, 0
        except (OSError, ValueError, IndexError):                # fini entre-temps
            continue
    return memory + sum(shared.values()), sum(erased.values())


def free_memory():
    with open('/proc/meminfo') as handle:
        return next(int(line.split()[1]) for line in handle if line.startswith('MemAvailable')) * 1024


def excess(folders, hidden):
    memory, erased = held_by_all(hidden)
    if memory > MEMORY_BYTES or free_memory() < FREE_MEMORY:
        return 'trop de mémoire'
    for folder in folders:
        size, entries = kept_by(folder)
        if size + erased > FOLDER_BYTES or entries > FOLDER_ENTRIES:
            return 'trop de fichiers écrits'
        room = os.statvfs(folder)
        if room.f_bavail * room.f_frsize < FREE_BYTES:
            return 'disque plein'
    return ''


def watch(program, folders, seconds):
    """Attend `program`, recueille ses orphelins, et l'arrête s'il prend trop ou dure trop. Rend son code."""
    checked, hidden = time.monotonic(), set()
    end = checked + seconds
    while True:
        ended, status = os.waitpid(-1, os.WNOHANG)
        if ended == program:
            return exit_code(status)
        if ended:
            continue
        time.sleep(0.05)
        if time.monotonic() - checked > 1:
            reason = 'trop long' if time.monotonic() > end else excess(folders, hidden)
            if reason:
                os.write(2, f'passage arrêté : {reason}\n'.encode())
                return 137
            checked = time.monotonic()


def bits(names):
    return sum(1 << RIGHTS.index(name) for name in names)


def close_calls():
    if os.uname().machine != 'x86_64':
        raise OSError('machine non prévue : ' + os.uname().machine)
    count = len(CLOSED_CALLS)                                    # sauts comptés jusqu'aux deux réponses finales
    steps = [(LOAD, 0, 0, 4), (EQUAL, 1, 0, X86_64), (ANSWER, 0, 0, KILLED), (LOAD, 0, 0, 0),
             (AT_LEAST, count + 4, 0, OTHER_CALL_TABLE),
             (EQUAL, 0, 2, LIMITS_CALL), (LOAD, 0, 0, 16), (EQUAL, count, count + 1, 0)]
    steps += [(EQUAL, count + 1 - i, 0, number) for i, number in enumerate(CLOSED_CALLS.values(), 1)]
    steps += [(ANSWER, 0, 0, ALLOWED), (ANSWER, 0, 0, REFUSED)]
    program = ctypes.create_string_buffer(b''.join(struct.pack('<HBBI', *step) for step in steps))
    wanted = struct.pack('<HxxxxxxQ', len(steps), ctypes.addressof(program))
    if libc.prctl(SET_SECCOMP, FILTER_MODE, wanted, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'seccomp')


def confine(read, write):
    version = call(CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(1))
    if version < FIRST_VERSION:
        raise OSError(f'Landlock {version} : version {FIRST_VERSION} au moins')
    # Fichiers, puis TCP (ouvrir, joindre), puis prises abstraites et signaux vers l'extérieur.
    asked = struct.pack('<QQQ', (1 << len(RIGHTS)) - 1, 3, 3)
    rules = call(CREATE_RULESET, asked, ctypes.c_size_t(len(asked)), ctypes.c_uint32(0))
    for paths, names in ((read, READ), (write, WRITE)):
        for path in paths:
            try:
                # Reste OUVERT dans le programme : un montage de Windows (`/mnt/d`) oublie un dossier refermé,
                # et la règle ne le reconnaîtrait plus. Un tel accès ne permet ni de lire ni d'écrire.
                handle = os.open(path, os.O_PATH)
                os.set_inheritable(handle, True)
            except FileNotFoundError:                # `/lib64` n'est pas partout
                continue
            allowed = names if os.path.isdir(path) else [n for n in names if n in OF_A_FILE]
            call(ADD_RULE, ctypes.c_int(rules), ctypes.c_int(1),
                 struct.pack('<Qi', bits(allowed), handle), ctypes.c_uint32(0))
    if libc.prctl(NO_NEW_PRIVILEGES, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'prctl')
    call(RESTRICT_SELF, ctypes.c_int(rules), ctypes.c_uint32(0))
    os.close(rules)
    close_calls()
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_BYTES, FILE_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (OPEN_FILES, OPEN_FILES))
    resource.setrlimit(resource.RLIMIT_NPROC, (PROCESSES, PROCESSES))
    if resource.getrlimit(resource.RLIMIT_CORE)[1]:              # 1, et non 0 : le seul qui n'écrit aucune image mémoire
        resource.setrlimit(resource.RLIMIT_CORE, (1, 1))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)                # Python l'ignore, et le programme en hériterait


if __name__ == '__main__':
    opened = json.loads(sys.argv[1])
    read, write = opened.get('read') or [], opened.get('write') or []
    with open('/proc/self/oom_score_adj', 'w') as handle:
        handle.write('1000')                                     # la mémoire manque : lui d'abord, jamais WAMA
    isolate(read, write, opened['parent'])
    program = os.fork()
    if program:
        os._exit(watch(program, [path for path in write if os.path.isdir(path)], opened['seconds']))
    confine(read, write)
    os.execv(sys.argv[2], sys.argv[2:])
