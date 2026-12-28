"""UNE SEULE CARD POUR PLUSIEURS FICHIERS — le choix de l'utilisateur AU DÉPÔT, pour toute app.

Décision de Fabien du 2026-12-08 (`WAMA_QUALITE.md`, D-g) : plusieurs fichiers déposés d'un coup font
une card par fichier (un lot), ou UNE card qui les porte tous — un interrupteur sur la zone de dépôt,
avec un défaut par app. Universalisé le 2026-12-28 (« il faudra bien universaliser ça à toutes les
apps ») : jusque-là, seul le Reader l'offrait (sa case « Un seul document »).

COMMENT une app met plusieurs fichiers sur une card (`gathering`) :
  * `joined` — la règle : les fichiers sont réunis en UN, bout à bout, dans l'ordre reçu, quand leur
               nature se réunit et que le port prend le résultat ;
  * `kept`   — le domaine DÉCLARE (`keeps_files`, `app_modes`) que son traitement lit tous les fichiers
               de ce port : la card les garde côte à côte, un rang par fichier (`port_fields`).
Le domaine déclare aussi son DÉFAUT (`one_card: True`).

La réunion se fait à la lecture commune du dépôt (`media_paths.received_work` / `received_port`) :
aucune vue d'app ne la connaît. Un refus se DIT et ne crée rien ; la voie ordinaire (une card par
fichier) reste offerte.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

#: Le champ POST de l'interrupteur, et l'argument de l'outil d'ajout de l'assistant.
ONE_CARD_FIELD = 'one_card'

#: Les formats où écrire des sons d'encodages différents : le premier que l'app prend, sans perte
#: d'abord.
_AUDIO_TARGETS = (('.flac', ('-c:a', 'flac')), ('.wav', ('-c:a', 'pcm_s16le')),
                  ('.mp3', ('-c:a', 'libmp3lame', '-q:a', '2')))
_TEXTS = ('.txt', '.md')
#: Le temps laissé à ffmpeg : la réunion a lieu PENDANT le dépôt.
_JOIN_TIMEOUT_S = 600


class GatherRefused(ValueError):
    """Des fichiers qui ne se réunissent pas — la raison se dit à l'utilisateur."""


def wants_one_card(post) -> bool:
    """L'interrupteur est-il posé dans ce dépôt ? (la règle de lecture d'un interrupteur du schéma)."""
    from wama.common.utils.param_schema import TRUTHY
    return str(post.get(ONE_CARD_FIELD, '')).strip().lower() in TRUTHY


def _family(name) -> str:
    """Ce qui se réunit ensemble : `pages` (images et PDF), `audio`, `video`, `text` — '' sinon. Un
    document Word n'en est pas : `document_export.join_docx` perd les images d'un document quelconque."""
    from wama.common.app_registry import category_of_path
    extension = Path(str(name)).suffix.lower()
    if extension == '.pdf':
        return 'pages'
    if extension in _TEXTS:
        return 'text'
    category = category_of_path(str(name))
    return {'image': 'pages', 'audio': 'audio', 'video': 'video'}.get(category, '')


def _keeps(app: str, port_id: str, domain: str = '') -> bool:
    """La card garde-t-elle PLUSIEURS fichiers sur ce port ? DÉCLARÉ par le domaine (`keeps_files`,
    `app_modes`) : vivre dans la table commune ne le dit pas — l'avatarizer y range son avatar et n'en
    lit qu'un."""
    from wama.common.utils.app_modes import get_domains
    return any(port_id in (d.get('keeps_files') or ()) for d in get_domains(app)
               if not domain or d.get('id') == domain)


#: Ce que la réunion d'une famille écrit, au choix : un port la prend si l'un de ces formats passe.
_PRODUCTS = {'pages': ('.pdf',), 'text': _TEXTS, 'audio': (), 'video': ()}


def gathering(app: str, port: dict, domain: str = '') -> dict:
    """Comment `port` met plusieurs fichiers sur UNE card : `{'how': 'kept' | 'joined', 'sets': […]}`,
    `sets` = les extensions qui se réunissent ENTRE ELLES (vide pour `kept` : toutes). `{}` quand il ne
    le peut pas : l'interrupteur ne s'affiche pas. Un port de CONTEXTE garde toujours ses fichiers
    (`app_registry.holds_several`) : il n'y a rien à choisir. Ne lève jamais : lu au rendu."""
    if not (isinstance(port, dict) and port.get('multi') and port.get('group') == 'travail'):
        return {}
    try:
        from wama.common.app_registry import file_natures, media_extensions, port_takes
        if _keeps(app, port.get('id'), domain):
            return {'how': 'kept', 'sets': []}
        types = file_natures(port)
        if not types:
            return {}
        sets = {}
        for extensions in media_extensions().values():
            for bare in extensions:
                family = _family(f'x.{bare}')
                if family and port_takes(app, types, f'x.{bare}'):
                    sets.setdefault(family, []).append(f'.{bare}')
        kept = [sorted(found) for family, found in sets.items()
                if not _PRODUCTS[family] or any(port_takes(app, types, f'x{e}') for e in _PRODUCTS[family])]
        return {'how': 'joined', 'sets': kept} if kept else {}
    except Exception:
        import logging
        logging.getLogger(__name__).debug('[gathered_files] port illisible : %s', port, exc_info=True)
        return {}


def one_card_default(app: str, domain: str = '') -> bool:
    """L'interrupteur est-il posé d'office ? Déclaré par le domaine (`one_card`, `app_modes`) ; sans
    déclaration : une card par fichier, comme toujours."""
    from wama.common.utils.app_modes import get_domains
    return any(d.get('one_card') for d in get_domains(app) if not domain or d.get('id') == domain)


def gather(app: str, port_id: str, received, domain: str = ''):
    """Ce que la vue de dépôt reçoit quand l'utilisateur veut UNE card : la même liste quand la card
    garde ses fichiers côte à côte, sinon UN fichier, leur réunion. Lève `GatherRefused`."""
    from wama.common.app_registry import studio_node_ports
    port = next((p for p in (studio_node_ports(app) or {}).get('inputs') or []
                 if p.get('id') == port_id), None) or {}
    how = gathering(app, port, domain)
    if how.get('how') == 'kept':
        return received
    extensions = {Path(str(f.name)).suffix.lower() for f in received}
    if not any(extensions <= set(found) for found in how.get('sets') or ()):
        raise GatherRefused(
            'Ces fichiers ne se réunissent pas sur une seule card ici : on réunit des images et des PDF, '
            'des sons, des vidéos ou des textes, sans les mélanger, quand cette entrée prend le résultat. '
            'Choisissez une card par fichier.')
    return type(received)([join_files(received, lambda name: _takes(app, port, name))])


def _takes(app: str, port: dict, name: str) -> bool:
    from wama.common.app_registry import file_natures, port_takes
    return port_takes(app, file_natures(port), name)


def join_files(files, takes):
    """UN `ReceivedInput` NEUF fait de `files` (une même famille), dans l'ordre — ni téléversé ni
    désigné : il n'a pas de provenance à retenir. Son nom est celui du premier ; `takes(nom)` dit les
    formats que l'entrée prend. Lève `GatherRefused`."""
    from contextlib import ExitStack
    with ExitStack() as stack:
        paths = [stack.enter_context(f.readable_path()) for f in files]
        extension, write = _PLANS[_family(files[0].name)](takes, files, paths)
        if not takes(f'x{extension}'):
            raise GatherRefused(f"Leur réunion donnerait un fichier {extension}, que cette entrée ne "
                                f'prend pas. Choisissez une card par fichier.')
        return _written(f'{Path(files[0].name).stem}{extension}', write)


def _written(name: str, write):
    """Le fichier que `write(chemin)` écrit, reçu comme un téléversement : il vit dans le fichier
    temporaire de Django (jamais en mémoire, une vidéo peut être lourde) et s'en va avec lui."""
    import mimetypes

    from django.core.files.uploadedfile import TemporaryUploadedFile

    from wama.common.utils.media_paths import ReceivedInput
    held = TemporaryUploadedFile(name, mimetypes.guess_type(name)[0] or 'application/octet-stream', 0, None)
    try:
        write(held.temporary_file_path())
        held.size = os.path.getsize(held.temporary_file_path())
        if not held.size:
            raise GatherRefused("La réunion n'a rien écrit : choisissez une card par fichier.")
    except BaseException:
        held.close()
        raise
    return ReceivedInput(name, held)


def _pages(takes, files, paths):
    from wama.common.utils.pdf_pages import pages_to_pdf
    return '.pdf', lambda target: pages_to_pdf(paths, target)


def _texts(takes, files, paths):
    def write(target):
        blocks = [Path(p).read_text(encoding='utf-8', errors='replace').strip() for p in paths]
        Path(target).write_text('\n\n'.join(b for b in blocks if b) + '\n', encoding='utf-8')
    extensions = {Path(f.name).suffix.lower() for f in files}
    return (extensions.pop() if len(extensions) == 1 else '.txt'), write


def _audios(takes, files, paths):
    if _same_encoding(files, paths):
        return Path(files[0].name).suffix.lower(), lambda target: _copy_streams(paths, target)
    extension, codec = next(((e, c) for e, c in _AUDIO_TARGETS if takes(f'x{e}')),
                            _AUDIO_TARGETS[0])

    def write(target):
        inputs = [arg for path in paths for arg in ('-i', str(path))]
        heads = ''.join(f'[{i}:a:0]' for i in range(len(paths)))
        _ffmpeg([*inputs, '-filter_complex', f'{heads}concat=n={len(paths)}:v=0:a=1[a]',
                 '-map', '[a]', *codec, target])
    return extension, write


def _videos(takes, files, paths):
    # Réencoder des vidéos pendant un dépôt ferait attendre la page plusieurs minutes : ce travail est
    # celui du Converter.
    if not _same_encoding(files, paths):
        raise GatherRefused("Ces vidéos n'ont pas le même format (codec, taille ou cadence) : elles ne "
                            'se réunissent pas sans être converties. Passez-les au Converter, ou '
                            'choisissez une card par fichier.')
    return Path(files[0].name).suffix.lower(), lambda target: _copy_streams(paths, target)


_PLANS = {'pages': _pages, 'text': _texts, 'audio': _audios, 'video': _videos}


def _same_encoding(files, paths) -> bool:
    """Les fichiers se suivent-ils sans réencoder ? Même extension, et mêmes flux image et son."""
    from wama.common.utils.media_probe import stream_layout
    if len({Path(f.name).suffix.lower() for f in files}) != 1:
        return False
    layouts = [stream_layout(p) for p in paths]
    return bool(layouts[0]) and all(layout == layouts[0] for layout in layouts)


def _copy_streams(paths, target) -> None:
    """Les flux de `paths` bout à bout, tels quels (démultiplexeur `concat` d'ffmpeg)."""
    import tempfile

    from wama.common.utils.ffmpeg_utils import adapt_path_for_ffmpeg, get_ffmpeg_exe
    exe = get_ffmpeg_exe()
    with tempfile.TemporaryDirectory(prefix='wama_join_') as folder:
        listing = Path(folder) / 'list.txt'
        quoted = (str(adapt_path_for_ffmpeg(str(p), exe)).replace("'", "'\\''") for p in paths)
        listing.write_text(''.join(f"file '{path}'\n" for path in quoted), encoding='utf-8')
        _ffmpeg(['-f', 'concat', '-safe', '0', '-i', str(listing), '-map', '0:v:0?', '-map', '0:a:0?',
                 '-c', 'copy', target])


def _ffmpeg(arguments) -> None:
    from wama.common.utils.ffmpeg_utils import run_ffmpeg
    try:
        run_ffmpeg(arguments, timeout=_JOIN_TIMEOUT_S)
    except subprocess.TimeoutExpired as exc:
        raise GatherRefused('La réunion de ces fichiers est trop longue : choisissez une card par '
                            'fichier.') from exc
    except (OSError, subprocess.CalledProcessError) as exc:
        import logging
        logging.getLogger(__name__).warning('[gathered_files] ffmpeg : %s',
                                            getattr(exc, 'stderr', '') or exc)
        raise GatherRefused("Ces fichiers n'ont pas pu être réunis : l'un d'eux est peut-être abîmé. "
                            'Choisissez une card par fichier.') from exc
