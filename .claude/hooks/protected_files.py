#!/usr/bin/env python3
"""Un fichier d'un élément PROTÉGÉ de WAMA ne se lit pas depuis une session de développement.

Décision de Fabien (2026-12-28, ROADMAP §16.4bis) : « des données sensibles ne [sont] lues ni par claude ni par un
autre modèle qui agirait directement dans le code de wama ». Les outils de l'assistant ont leur porte
(`wama/common/services/protected_reading.py`) ; une session, elle, ouvre `media/` sans passer par WAMA.

WAMA écrit `logs/protected_files.json` (`services/protected_files.py`) : des empreintes de chemins relatifs à
`media/`, avec leur niveau. « Données sensibles » : refusé. « Verrouillée », ou un dossier qui en contient :
l'accord de l'utilisateur est demandé.

Ce que ce crochet ne voit pas : un programme qui construit lui-même ses chemins, ou qui lit la base."""
import hashlib
import json
import os
import posixpath
import re
import sys

NAME = os.path.join('logs', 'protected_files.json')
UNKNOWN = ("La liste des fichiers protégés de WAMA est absente ou illisible (logs/protected_files.json, récrite toutes "
           "les dix minutes par WAMA en marche) : rien ne dit si ce fichier est protégé.")
#: Où une cible commence : après `media/`, ou à `users/<compte>/` quand la commande s'y est déjà placée. Elle va au
#: plus loin jusqu'au guillemet qui la ferme.
TARGET = re.compile(r"""(?:^|[/\\\s'"=(<>|;&:`])media[/\\]|(?<![\w/\\])(?=users[/\\]\d+[/\\])""", re.I)
CLOSED = re.compile(r"""['"\n]""")
#: Ce qui sépare deux commandes, ou une commande de sa redirection.
SHELL = re.compile(r'[|;&<>()`]')
PATTERN = re.compile(r'[*?\[{]')
#: `media` lui-même, en argument d'une commande.
WHOLE = re.compile(r'(?:^|\s)(?:\S*[/\\])?media[/\\]?(?=\s|$|[;|&)])', re.I)
QUOTED = re.compile(r""""[^"]*"|'[^']*'""")
#: Là où WAMA range des fichiers de personnes : sans liste, on ne demande que pour eux.
PEOPLE = re.compile(r'(users|media_library)([/\\]|$)|$', re.I)


def lists():
    """Où chercher la liste : ce dossier, puis le dépôt principal quand on est dans un worktree."""
    here = os.environ.get('CLAUDE_PROJECT_DIR') or os.getcwd()
    yield os.path.join(here, NAME)
    try:
        with open(os.path.join(here, '.git'), encoding='utf-8') as handle:      # un worktree : `gitdir: <dépôt>/.git/…`
            main = handle.read().partition('gitdir:')[2].strip().replace('\\', '/').partition('/.git/')[0]
    except OSError:
        return
    yield os.path.join(main, NAME)
    drive = re.match(r'/mnt/([a-z])/(.*)', main) or re.match(r'([A-Za-z]):/(.*)', main)
    if drive:                                                        # créé de l'autre côté (WSL, Windows)
        for form in ('/mnt/%s/%s', '%s:/%s'):
            yield os.path.join(form % (drive.group(1).lower(), drive.group(2)), NAME)


def read_list():
    for path in lists():
        try:
            with open(path, encoding='utf-8') as handle:
                listed = json.load(handle)
            return {'files': dict(listed['files']), 'folders': set(listed['folders'])}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None


def fingerprint(rel):
    return hashlib.sha256(rel.replace('\\', '/').strip('/').lower().encode('utf-8')).hexdigest()


def targets(tool_input):
    """Les chemins relatifs à `media/` que l'appel nomme, chacun d'eux : un mot seul, la même chaîne avec ses
    espaces, et ce qui précède un séparateur collé. Un motif (`users/1/*.txt`) vise le dossier qui le porte."""
    for key in ('file_path', 'path', 'notebook_path', 'pattern', 'glob', 'command'):
        text = str(tool_input.get(key) or '').replace('\\ ', ' ')
        for start in TARGET.finditer(text):
            words = CLOSED.split(text[start.end():], maxsplit=1)[0].split(' ')
            for n in range(1, len(words) + 1):
                said = ' '.join(words[:n])
                for written in {said.rstrip(');|&,'), SHELL.split(said, maxsplit=1)[0]}:
                    whole = PATTERN.split(written, maxsplit=1)[0]
                    if whole != written:
                        whole = whole.replace('\\', '/').rpartition('/')[0]
                        if not whole:                            # `media/*` : tout `media`
                            yield ''
                    rel = posixpath.normpath(whole.replace('\\', '/')).strip('/')
                    if rel not in ('', '.') and not rel.startswith('..'):
                        yield rel
    # `media` même : `Grep`/`Glob` posés dessus, ou l'argument d'une commande — pas un texte entre guillemets.
    if (re.search(r'(^|[/\\])media[/\\]?$', str(tool_input.get('path') or ''), re.I)
            or WHOLE.search(QUOTED.sub(' ', str(tool_input.get('command') or '')))):
        yield ''


def decide(tool_input, listed):
    """`(décision, raison)`, ou None quand rien de protégé n'est visé."""
    answer = None
    if listed is None:
        return ('ask', UNKNOWN) if any(PEOPLE.match(rel) for rel in targets(tool_input)) else None
    if not listed['files']:
        return None
    for rel in targets(tool_input):
        level = listed['files'].get(fingerprint(rel))
        if level == 'sensitive':
            return 'deny', ("Ce fichier porte des données marquées « Données sensibles » dans WAMA : aucun modèle "
                            "au-delà d'un hébergement souverain ne le lit. Ne cherche pas un autre chemin.")
        if level or not rel or fingerprint(rel) in listed['folders']:
            answer = 'ask', ("Ce fichier, ou ce dossier, porte un élément protégé dans WAMA (« Protection ») : il ne "
                             "se lit que sur la demande explicite de l'utilisateur.")
    return answer


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return                                   # entrée illisible : ce n'est pas un appel d'outil
    asked = dict(data.get('tool_input') or {})
    if data.get('tool_name') == 'Grep':
        asked.pop('pattern', None)               # ce qu'on cherche DANS les fichiers, pas un chemin
    answer = decide(asked, read_list())
    if answer:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': answer[0],
                                                 'permissionDecisionReason': answer[1]}}))


if __name__ == '__main__':
    main()
