"""Lance un programme qui ne peut RIEN ouvrir hors des dossiers nommés (Landlock, le noyau Linux).

Un programme qui lit des fichiers déposés par n'importe qui a des lecteurs qu'on ne relit pas tous : le
2026-12-27, le nom d'une image dans un GLB faisait écrire Blender où le déposant voulait. Ici c'est le noyau
qui refuse, quel que soit le lecteur en défaut.

    python -I -S confined_run.py '{"read": [...], "write": [...]}' programme argument…

`read` : dossiers ou fichiers lus et exécutés. `write` : dossiers lus et écrits. Tout le reste est fermé, les
connexions TCP comprises (pas UDP : Landlock ne le voit pas), et le programme lancé ne peut pas s'en défaire.
Un noyau sans Landlock : RIEN n'est lancé. Tourne sans WAMA ni bibliothèque : `-I -S` le garde hors de tout environnement.
"""
import ctypes
import json
import os
import struct
import sys

CREATE_RULESET, ADD_RULE, RESTRICT_SELF = 444, 445, 446          # les mêmes sur toute architecture
NO_NEW_PRIVILEGES = 38
#: Droits sur les fichiers, dans l'ordre du noyau (`linux/landlock.h`) ; leur nombre dépend de sa version.
RIGHTS = ('execute', 'write_file', 'read_file', 'read_dir', 'remove_dir', 'remove_file', 'make_char', 'make_dir',
          'make_reg', 'make_sock', 'make_fifo', 'make_block', 'make_sym', 'refer', 'truncate', 'ioctl_dev')
KNOWN_BY = {1: 13, 2: 14, 3: 15, 4: 15}
#: Avant elle, un fichier fermé en écriture se VIDAIT encore.
FIRST_VERSION = 3
READ = ('execute', 'read_file', 'read_dir')
#: Ni périphérique ni prise : un dossier de travail n'en a pas besoin.
WRITE = ('write_file', 'read_file', 'read_dir', 'remove_dir', 'remove_file', 'make_dir', 'make_reg', 'make_fifo',
         'make_sym', 'refer', 'truncate')
#: Seuls droits qu'un FICHIER accepte : les autres sont ceux d'un dossier.
OF_A_FILE = ('execute', 'write_file', 'read_file', 'truncate', 'ioctl_dev')

libc = ctypes.CDLL(None, use_errno=True)


def call(number, *arguments):
    done = libc.syscall(ctypes.c_long(number), *arguments)
    if done < 0:
        raise OSError(ctypes.get_errno(), 'Landlock : ' + os.strerror(ctypes.get_errno()))
    return done


def bits(names, known):
    return sum(1 << RIGHTS.index(name) for name in names if RIGHTS.index(name) < known)


def confine(read, write):
    version = call(CREATE_RULESET, None, ctypes.c_size_t(0), ctypes.c_uint32(1))
    if version < FIRST_VERSION:
        raise OSError(f'Landlock {version} : version {FIRST_VERSION} au moins')
    known = KNOWN_BY.get(version, len(RIGHTS))
    # Fichiers, puis TCP (ouvrir, joindre), puis prises abstraites et signaux vers l'extérieur.
    asked = struct.pack('<Q', (1 << known) - 1) + (struct.pack('<Q', 3) if version >= 4 else b'') + (
        struct.pack('<Q', 3) if version >= 6 else b'')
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
                 struct.pack('<Qi', bits(allowed, known), handle), ctypes.c_uint32(0))
    if libc.prctl(NO_NEW_PRIVILEGES, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), 'prctl')
    call(RESTRICT_SELF, ctypes.c_int(rules), ctypes.c_uint32(0))
    os.close(rules)


if __name__ == '__main__':
    opened = json.loads(sys.argv[1])
    confine(opened.get('read') or [], opened.get('write') or [])
    os.execv(sys.argv[2], sys.argv[2:])
