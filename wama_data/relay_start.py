"""
Prépare ce PC et lance le relais LSL (2026-12-30, `ROADMAP §32.8`) : double-clic sur `Demarrer.bat`, qui l'appelle.

Chaque étape s'écrit dans cette fenêtre ET se dit à WAMA, dont la page guide la personne. Rien ne s'installe hors du
dossier où ce fichier est posé (`python-du-relais`) ; l'effacer retire tout.
"""
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWN = HERE / 'python-du-relais'
WANTED = 'pylsl==1.20.1'


def _read(name):
    path = HERE / name
    return path.read_text(encoding='utf-8-sig').strip() if path.is_file() else ''


def _run(*command):
    """La sortie passe à l'écran au fil de l'eau ; ses dernières lignes reviennent, pour WAMA."""
    with subprocess.Popen(list(map(str, command)), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace') as done:
        lines = []
        for line in done.stdout:
            print('   ' + line.rstrip())
            lines = [*lines, line.strip()][-4:]
    return done.returncode, ' '.join(lines)


def main():
    from relay import Progress
    server, key, proxy = _read('wama.txt'), _read('cle.txt'), _read('proxy.txt')
    tell = Progress(server, key)
    if sys.version_info < (3, 9):
        print('Le Python de ce PC est trop ancien (3.9 au moins) : https://www.python.org/downloads/')
        tell('failed', f'Python {sys.version.split()[0]}', 'python_old')
        return 1

    def stop(text, code):
        print('\nARRÊT : ' + text)
        tell('failed', text, code)
        return 1
    print('1/3  Joindre WAMA…')
    tell('python', f'Python {sys.version.split()[0]}')
    if tell.status == 200:
        print(f'     {server} répond.')
    elif isinstance(tell.status, int):
        print(f"\nARRÊT : WAMA refuse la clé de ce relais (réponse {tell.status}). Le télécharger de nouveau depuis WAMA.")
        return 1
    else:
        print(f"     {urllib.parse.urlsplit(server).netloc} ne répond pas ({tell.status}).\n     L'enregistrement se fera quand même sur ce PC ; "
              "l'envoi partira dès que WAMA répondra.")
    python = OWN / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
    print('2/3  Préparer LSL dans ce dossier…')
    if not python.is_file():
        tell('install', 'Python du relais')
        code, last = _run(sys.executable, '-m', 'venv', OWN)
        if code:
            return stop(last, 'venv')
    if subprocess.run([str(python), '-c', 'import pylsl'], capture_output=True).returncode:
        tell('install', WANTED)
        code, last = _run(python, '-m', 'pip', 'install', '--disable-pip-version-check', *(['--proxy', proxy] if proxy else []), WANTED)
        if code:
            return stop(last, 'pip')
        code, last = _run(python, '-c', 'import pylsl')
        if code:
            return stop(last, 'liblsl')
    print('3/3  Écouter. Tout est gardé dans « prises » et envoyé à WAMA.\n')
    tell('searching')
    return subprocess.run([str(python), str(HERE / 'relay_lsl.py'), server, str(HERE / 'prises'), '--token-file', str(HERE / 'cle.txt')]).returncode


if __name__ == '__main__':
    raise SystemExit(main())
