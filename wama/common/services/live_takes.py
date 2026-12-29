"""Une PRISE en direct écrite sur le serveur PENDANT qu'elle a lieu, par petits paquets (2026-12-28, Fabien : « la
méthode habituelle des buffers avec écriture par paquets », « l'acquisition doit être locale sur le pc distant +
streaming vers WAMA pour être sûr de ne rien perdre » ; `ROADMAP §32.8`).

Le navigateur tient les appareils (`common/js/wama-capture.js`) et envoie ce qu'il enregistre au fil de l'eau
(`common/js/wama-live-take.js`, qui en garde une copie sur le poste jusqu'à la fin). Ici : un dossier par prise,
un fichier par source, dans le dossier temporaire de la personne — sa durée de conservation
(`retention.purge_expired_temp`) et son compte de fichiers s'y appliquent, et une card qui les prend les POINTE
(`media_paths.received_port`, la voie des fichiers désignés) : rien n'est recopié, aucune route d'ajout ne change.

L'ÉTAT D'UNE PRISE EST LA TAILLE DE SES FICHIERS : un paquet dit OÙ il s'écrit. Renvoyé (réseau coupé avant la
réponse), il réécrit les mêmes octets à la même place ; en avance, il est refusé avec la taille attendue. Aucun
compteur à tenir, aucune ligne en base, et une prise interrompue se retrouve telle quelle (`takes_of`).

LA SYNCHRONISATION (2026-12-29) : l'axe commun est l'HEURE DE WAMA. Chaque réponse la donne (`take_views`), et qui
enregistre en déduit l'écart de sa propre horloge. Le DÉPART d'une source (`began`) entre dans le NOM de son
fichier au premier paquet : il le suit partout où une card le pointe, là où un fichier d'à côté, que rien ne
désigne, partirait avec le ménage du dossier temporaire.
"""
from __future__ import annotations

import logging
import re
import secrets
import shutil
from pathlib import Path

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

FOLDER = 'takes'
#: Ce qu'une source peut être, et les fichiers qu'un navigateur en fait (Chrome et Firefox : webm / ogg ;
#: Safari : mp4). Un appareil de mesure sera une sorte de plus.
KINDS = {
    'camera': {'label': 'Caméra', 'icon': 'fas fa-video', 'extensions': ('.webm', '.mp4')},
    'screen': {'label': 'Écran', 'icon': 'fas fa-display', 'extensions': ('.webm', '.mp4')},
    'microphone': {'label': 'Micro', 'icon': 'fas fa-microphone', 'extensions': ('.weba', '.ogg', '.m4a')},
}
#: Ce qu'un navigateur ne tient pas : une sorte qu'un MONDE déclare (`register_kind`), envoyée par un poste.
_PUSHED_KINDS: dict = {}
MOST_SOURCES = 16
#: Un paquet porte quelques secondes ; au-delà, c'est un fichier entier, qui a sa voie (l'import).
PACKET_MAX = 32 * 1024 * 1024
#: Ce que le disque des médias garde toujours : une prise s'arrête avant de le remplir.
FREE_MIN = 20 * 1024 ** 3
#: Un fichier écrit il y a moins longtemps appartient à une prise en cours, dans une autre page.
STILL_WRITING_S = 15
_TOKEN = re.compile(r'\d{8}-\d{6}-[0-9a-f]{8}')
#: `<rang>[-<départ, ms>]_<nom>` : le fichier d'une source, dans le dossier de sa prise.
_SOURCE_NAME = re.compile(r'(\d{2})(?:-(\d+))?_(.*)', re.DOTALL)
#: Un départ annoncé un peu en avance : l'erreur d'une horloge mesurée à travers un réseau.
_AHEAD_S = 60


class TakeRefused(ValueError):
    """Un refus que la personne peut lire ; `expected` : la taille où le prochain paquet doit s'écrire."""

    def __init__(self, message, status=400, expected=None):
        super().__init__(message)
        self.status, self.expected = status, expected


def register_kind(key: str, *, label: str, icon: str, extensions) -> None:
    """Une sorte de source de plus, déclarée par le monde qui sait la lire. Idempotent."""
    if key in KINDS:
        raise ValueError(f"la sorte « {key} » est déjà celle d'un navigateur")
    _PUSHED_KINDS[key] = {'label': label, 'icon': icon, 'extensions': tuple(extensions)}


def _root(user) -> Path:
    return Path(settings.MEDIA_ROOT) / 'users' / str(user.pk) / 'temp' / FOLDER


def _folder(user, token) -> Path:
    folder = _root(user) / str(token)
    if not _TOKEN.fullmatch(str(token)) or not folder.is_dir():
        raise TakeRefused("Cette prise n'existe pas, ou plus.", status=404)
    return folder


def _file(folder: Path, rank: int) -> Path:
    found = sorted(folder.glob(f'{int(rank):02d}[-_]*'))
    if not found:
        raise TakeRefused("Cette source ne fait pas partie de la prise.", status=404)
    return found[0]


def _room(folder: Path) -> None:
    if shutil.disk_usage(folder).free < FREE_MIN:
        raise TakeRefused("Le disque de WAMA est presque plein : l'enregistrement s'arrête ici. Ce qui est déjà "
                          "enregistré est gardé.", status=507)


def _of_a_take(path):
    """Le nom d'un fichier de prise, décomposé ; None pour tout autre fichier."""
    folder = Path(path).parent
    in_a_take = folder.parent.name == FOLDER and _TOKEN.fullmatch(folder.name)
    return _SOURCE_NAME.fullmatch(Path(path).name) if in_a_take else None


def shown_name(path) -> str:
    """Le nom d'un fichier tel qu'une card le montre : celui d'une prise sans le rang ni le départ que porte son
    fichier (`01_vue-de-face.webm` → `vue-de-face.webm`), tout autre tel quel (« 01_intro.mp4 » est à la personne)."""
    found = _of_a_take(path)
    return found[3] if found else Path(path).name


def began_at(path):
    """L'heure de WAMA (secondes) où cette source a commencé, ou None : un fichier venu d'ailleurs, une prise
    d'avant cette mesure."""
    found = _of_a_take(path)
    return int(found[2]) / 1000 if found and found[2] else None


def _described(path: Path) -> dict:
    return {'path': path.relative_to(settings.MEDIA_ROOT).as_posix(), 'name': shown_name(path),
            'rank': int(path.name[:2]), 'size': path.stat().st_size}


def open_take(user, sources) -> dict:
    """Une prise de plus : `sources` = `[{kind, label, extension}]`, dans l'ordre de la personne. Rend
    `{take, files}`, un fichier vide par source, à son rang."""
    from django.utils.text import slugify
    if not isinstance(sources, list) or not 0 < len(sources) <= MOST_SOURCES:
        raise TakeRefused(f'Une prise a de 1 à {MOST_SOURCES} sources.')
    names = []
    for rank, source in enumerate(sources, 1):
        kind = {**_PUSHED_KINDS, **KINDS}.get((source or {}).get('kind')) if isinstance(source, dict) else None
        extension = str((source or {}).get('extension') or '').lower() if kind else ''
        if not kind or extension not in kind['extensions']:
            raise TakeRefused("Cette source ne s'enregistre pas dans WAMA.")
        label = slugify(str(source.get('label') or kind['label']))[:60] or slugify(kind['label'])
        names.append(f'{rank:02d}_{label}{extension}')
    _root(user).mkdir(parents=True, exist_ok=True)
    _room(_root(user))
    folder = _root(user) / f"{timezone.localtime():%Y%m%d-%H%M%S}-{secrets.token_hex(4)}"
    folder.mkdir()
    for name in names:
        (folder / name).touch()
    return {'take': folder.name, 'files': [_described(folder / name) for name in names]}


def _dated(path: Path, began: float) -> Path:
    """Le fichier d'une source, renommé avec son départ — une fois, avant que personne ne le désigne."""
    if not 0 < began <= timezone.now().timestamp() + _AHEAD_S:
        raise TakeRefused("Le départ annoncé n'est pas à l'heure de WAMA.")
    rank, known, name = _SOURCE_NAME.fullmatch(path.name).groups()
    return path if known else path.rename(path.with_name(f'{rank}-{round(began * 1000)}_{name}'))


def write_packet(user, token, rank, offset: int, data: bytes, began: float | None = None) -> int:
    """Écrit un paquet à sa place et rend la taille du fichier. `began` : l'heure de WAMA où la source a commencé,
    dite avec son premier paquet."""
    path = _file(_folder(user, token), rank)
    size = path.stat().st_size
    if offset < 0 or offset > size:
        raise TakeRefused("Il manque un morceau avant celui-ci.", status=409, expected=size)
    if len(data) > PACKET_MAX:
        raise TakeRefused('Ce morceau est trop gros.', status=413, expected=size)
    _room(path.parent)
    if began is None and offset == 0 and data:         # reprise après une page fermée : le départ est celui de la prise
        began = next((known for known in map(began_at, sorted(path.parent.iterdir())) if known), None)
    if began is not None and offset == 0:
        path = _dated(path, began)
    with open(path, 'r+b') as out:
        out.seek(offset)
        out.write(data)
    return max(size, offset + len(data))


def finish_take(user, token, partial: bool = False) -> dict:
    """La prise est complète : ses fichiers, prêts à être désignés sur le port d'une card. Une source qui n'a rien
    donné est retirée, et dite (`empty`). Terminer deux fois rend la même chose. `partial` : il en manque encore
    sur le poste — rien n'est retiré ni rangé, la suite s'écrira à sa place."""
    folder = _folder(user, token)
    if partial:
        return {'take': folder.name, 'empty': [], 'files': [_described(p) for p in sorted(folder.iterdir())
                                                            if p.stat().st_size]}
    empty, kept = [], []
    for path in sorted(folder.iterdir()):
        if path.stat().st_size:
            kept.append(_closed_sound(path))
        else:
            empty.append(_described(path)['name'])
            path.unlink()
    if not kept:
        folder.rmdir()
        raise TakeRefused("Rien n'a été enregistré.", status=422)
    return {'take': folder.name, 'files': [_described(path) for path in kept], 'empty': empty}


#: Le son d'un navigateur arrive dans un conteneur sans durée, sous une extension que les apps ne lisent pas.
_SOUND_CONTAINERS = {'opus': '.ogg', 'vorbis': '.ogg', 'aac': '.m4a'}


def _closed_sound(path: Path) -> Path:
    """Un SON rangé dans un conteneur que les apps lisent, sa durée comprise — recopié, jamais ré-encodé. Une image
    animée attend le ▶ : la recopier demande un temps qu'une réponse de page n'a pas. En cas d'échec, l'original."""
    if path.suffix not in KINDS['microphone']['extensions']:
        return path
    from wama.common.utils.ffmpeg_utils import run_ffmpeg
    from wama.common.utils.media_probe import stream_layout
    try:
        codecs = [layout[1] for layout in stream_layout(str(path)) if layout[0] == 'a:0']
        extension = _SOUND_CONTAINERS.get(codecs[0]) if codecs else None
        if not extension or extension == path.suffix:
            return path
        target = path.with_suffix(extension)
        run_ffmpeg(['-i', path, '-map', '0:a:0', '-c', 'copy', target], timeout=60)
    except Exception:
        logger.warning('[live_takes] son gardé tel quel : %s', path.name, exc_info=True)
        return path
    path.unlink()
    return target


def discard_take(user, token) -> None:
    """La personne renonce à cette prise. Un fichier qu'une card utilise reste où il est."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    folder = _folder(user, token)
    for path in list(folder.iterdir()):
        if not is_referenced_elsewhere(path.relative_to(settings.MEDIA_ROOT).as_posix()):
            path.unlink()
    if not any(folder.iterdir()):
        folder.rmdir()


def takes_of(user) -> list:
    """Les prises gardées qu'aucune card n'a encore prises — une page fermée en plein enregistrement se retrouve
    ici, ce qu'un poste envoie en ce moment aussi. `[{take, began, files, waiting, writing}]`, la plus récente
    d'abord ; `waiting` : les rangs dont WAMA n'a encore rien, que le poste a peut-être gardés."""
    from wama.common.utils.file_references import referenced_outside
    root, found = _root(user), []
    if not root.is_dir():
        return found
    for folder in sorted(root.iterdir(), reverse=True):
        if not folder.is_dir() or not _TOKEN.fullmatch(folder.name):
            continue
        files = [_described(path) for path in sorted(folder.iterdir()) if path.stat().st_size]
        if files:
            began = f'{folder.name[6:8]}/{folder.name[4:6]}/{folder.name[:4]} à {folder.name[9:11]}:{folder.name[11:13]}'
            age = max(0, timezone.now().timestamp() - max(path.stat().st_mtime for path in folder.iterdir()))
            found.append({'take': folder.name, 'began': began, 'files': files, 'writing': age < STILL_WRITING_S,
                          'waiting': [int(p.name[:2]) for p in sorted(folder.iterdir()) if not p.stat().st_size]})
    # Demandé toutes les cinq secondes par une page ouverte : une seule question pour toutes les prises.
    used = referenced_outside([f['path'] for take in found for f in take['files']], set())
    return [take for take in found if not any(f['path'] in used for f in take['files'])]
