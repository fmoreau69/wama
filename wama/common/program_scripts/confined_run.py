"""Lance un programme qui ne peut RIEN ouvrir hors des dossiers nommés (Landlock et seccomp, le noyau Linux).

Un programme qui lit des fichiers déposés par n'importe qui a des lecteurs qu'on ne relit pas tous : le
2026-12-27, le nom d'une image dans un GLB faisait écrire Blender où le déposant voulait. Ici c'est le noyau
qui refuse, quel que soit le lecteur en défaut.

    python -I -S confined_run.py '{"read": [...], "write": [...]}' programme argument…

`read` : dossiers ou fichiers lus et exécutés. `write` : dossiers lus et écrits, sans lien symbolique : celui qui
reprend la sortie le suivrait. Landlock ferme le reste des fichiers et les signaux ; seccomp ce qu'il ne voit pas,
toute prise réseau (Internet, UDP, prises locales nommées) et le changement des droits ou des dates d'un fichier.
Un fichier écrit est borné. Le programme lancé ne peut pas s'en défaire. Il reste possible de demander si un chemin
EXISTE et sa taille (`stat`).
Un noyau (avant 6.12) ou une machine (hors x86-64) qui n'offre pas tout cela : RIEN n'est lancé. Tourne sans WAMA
ni bibliothèque : `-I -S` le garde hors de tout environnement.
"""
import ctypes
import json
import os
import resource
import signal
import struct
import sys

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
#: Un fichier écrit n'est pas plus gros : le programme est arrêté.
FILE_BYTES = 4 * 1024 ** 3

#: Appels refusés sur x86-64 : ouvrir une prise (par `io_uring` aussi) ; changer par son CHEMIN les droits, le
#: propriétaire, les dates ou les attributs d'un fichier, ce que Landlock laisse faire partout.
CLOSED_CALLS = {
    'socket': 41, 'io_uring_setup': 425, 'chmod': 90, 'fchmodat': 268, 'fchmodat2': 452, 'chown': 92, 'lchown': 94,
    'fchownat': 260, 'utime': 132, 'utimes': 235, 'futimesat': 261, 'utimensat': 280, 'setxattr': 188,
    'lsetxattr': 189, 'removexattr': 197, 'lremovexattr': 198, 'setxattrat': 463, 'removexattrat': 466}
X86_64, OTHER_CALL_TABLE = 0xC000003E, 0x40000000
SET_SECCOMP, FILTER_MODE = 22, 2
LOAD, EQUAL, AT_LEAST, ANSWER = 0x20, 0x15, 0x35, 0x06          # instructions du filtre (`linux/bpf_common.h`)
ALLOWED, REFUSED, KILLED = 0x7FFF0000, 0x00050000 | 13, 0x80000000                      # 13 : EACCES

libc = ctypes.CDLL(None, use_errno=True)


def call(number, *arguments):
    done = libc.syscall(ctypes.c_long(number), *arguments)
    if done < 0:
        raise OSError(ctypes.get_errno(), 'Landlock : ' + os.strerror(ctypes.get_errno()))
    return done


def bits(names):
    return sum(1 << RIGHTS.index(name) for name in names)


def close_calls():
    if os.uname().machine != 'x86_64':
        raise OSError('machine non prévue : ' + os.uname().machine)
    last = len(CLOSED_CALLS) + 1                                 # sauts comptés jusqu'aux deux réponses finales
    steps = [(LOAD, 0, 0, 4), (EQUAL, 1, 0, X86_64), (ANSWER, 0, 0, KILLED), (LOAD, 0, 0, 0),
             (AT_LEAST, last, 0, OTHER_CALL_TABLE)]
    steps += [(EQUAL, last - i, 0, number) for i, number in enumerate(CLOSED_CALLS.values(), 1)]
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
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)                # Python l'ignore, et le programme en hériterait


if __name__ == '__main__':
    opened = json.loads(sys.argv[1])
    confine(opened.get('read') or [], opened.get('write') or [])
    os.execv(sys.argv[2], sys.argv[2:])
