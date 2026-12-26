"""
Browser-compatibility helpers for video files.

These are *infrastructure* primitives — sync, blocking, no progress UI.
They live in ``wama/common/`` because multiple apps need to take a video
file of unknown codec and make it playable in a ``<video>`` HTML element
(typical scenario: user drags an iPhone HEVC clip into an upload zone,
the browser can't preview it, we need it in H.264).

For *user-driven* conversions with progress UI, format selection, batch,
etc., go through the Converter app instead — Converter will eventually
consume these same helpers as its trivial H.264 backend, with async
queueing on top.

Public surface
--------------
- ``BROWSER_COMPATIBLE_CODECS``  : frozenset of codec names browsers play
- ``get_video_codec(path)``      : ffprobe wrapper, returns codec name lowercased
- ``is_browser_compatible_codec(codec)`` : set membership check
- ``ensure_h264(path)``          : if codec is not browser-compatible, re-encode
                                   to H.264 .mp4 (promotes .avi → .mp4 when needed)
"""
from __future__ import annotations

import logging
import os
import subprocess
from typing import Optional, Union

logger = logging.getLogger(__name__)


# Codecs HTML5 ``<video>`` can play across Chrome/Firefox/Safari/Edge (modern
# versions). HEVC is acceptable in Safari and recent Chrome; the others are
# universally supported. AVI/MJPG/mp4v/ProRes/DNxHD all need re-encoding.
BROWSER_COMPATIBLE_CODECS: frozenset[str] = frozenset({
    'h264', 'hevc', 'vp8', 'vp9', 'av1',
})


def get_video_codec(file_path: str, *, timeout: int = 10) -> Optional[str]:
    """
    Return the codec name of the first video stream, lowercased
    (e.g. ``'h264'``, ``'mjpeg'``, ``'mpeg4'``). Returns ``None`` when
    ffprobe is unavailable, the file is unreadable, or there is no video
    stream.
    """
    try:
        from wama.common.utils.ffmpeg_utils import get_ffprobe_exe, adapt_path_for_ffmpeg
        _fp = get_ffprobe_exe()
        result = subprocess.run(
            [_fp, '-v', 'error', '-select_streams', 'v:0',
             '-show_entries', 'stream=codec_name',
             '-of', 'csv=p=0', adapt_path_for_ffmpeg(file_path, _fp)],
            capture_output=True, text=True, timeout=timeout,
        )
    except FileNotFoundError:
        logger.warning("ffprobe not found — cannot detect codec")
        return None
    except Exception as exc:
        logger.warning(f"Codec detection failed for {file_path}: {exc}")
        return None
    codec = (result.stdout or '').strip().lower()
    return codec or None


def is_browser_compatible_codec(codec: Optional[str]) -> bool:
    """True when the codec is one HTML5 ``<video>`` can play directly."""
    return bool(codec) and codec.lower() in BROWSER_COMPATIBLE_CODECS


def _transcode(source: str, target: str, args: list, *, timeout: int) -> bool:
    """Réencode `source` vers `target` avec les options ffmpeg `args`, par un fichier temporaire
    voisin qui ne remplace `target` qu'une fois complet — un échec ne laisse ni demi-fichier ni
    `target` abîmé. Rend True si `target` est écrit. Partagé par `ensure_h264` et la copie de
    lecture : chacun garde SA recette, le geste d'écriture n'existe qu'une fois."""
    tmp = target + '.tmp.mp4'
    try:
        from wama.common.utils.ffmpeg_utils import adapt_path_for_ffmpeg, get_ffmpeg_exe
        ffmpeg = get_ffmpeg_exe()
        proc = subprocess.run(
            [ffmpeg, '-y', '-v', 'error', '-i', adapt_path_for_ffmpeg(source, ffmpeg), *args,
             adapt_path_for_ffmpeg(tmp, ffmpeg)],
            capture_output=True, text=True, timeout=timeout)
        ok = proc.returncode == 0 and os.path.isfile(tmp)
        if not ok:
            logger.error(f"ffmpeg re-encode failed for {source}: {(proc.stderr or '')[-500:]}")
    except Exception as exc:
        logger.warning(f"ffmpeg invocation failed for {source}: {exc}")
        ok = False
    if not ok:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    os.replace(tmp, target)
    return True


def ensure_h264(file_path: str, *, timeout: int = 1800) -> Union[bool, str]:
    """
    Ensure a video is browser-compatible. When the codec is already in
    ``BROWSER_COMPATIBLE_CODECS``, the function is a no-op. Otherwise the
    file is re-encoded to H.264 (libx264, CRF 18 = visually lossless) in
    place, and the result is returned as a path.

    The output container is promoted from ``.avi`` to ``.mp4`` when needed
    (typical scenario : OpenCV MJPG fallback that wrote a ``.avi`` whose
    extension lies about the actual codec). The original ``.avi`` is
    removed after successful re-encode.

    Returns
    -------
    - ``False``  : no conversion was needed *or* the conversion failed (the
                   caller can keep using the original path).
    - ``str``    : the final file path. May differ from ``file_path`` if the
                   extension was promoted ; callers should update DB pointers
                   accordingly.
    """
    codec = get_video_codec(file_path)
    if codec is None:
        # ffprobe absent or file unreadable — bail out, caller decides
        return False
    if is_browser_compatible_codec(codec):
        return False

    base, ext = os.path.splitext(file_path)
    target_path = base + '.mp4' if ext.lower() == '.avi' else file_path

    logger.info(
        f"Video codec '{codec}' not browser-compatible, re-encoding to H.264: "
        f"{file_path} → {target_path}"
    )

    if not _transcode(file_path, target_path,
                      ['-c:v', 'libx264', '-preset', 'fast', '-crf', '18',
                       '-pix_fmt', 'yuv420p', '-c:a', 'copy', '-movflags', '+faststart'],
                      timeout=timeout):
        return False

    # If the extension changed, drop the legacy file.
    if target_path != file_path and os.path.exists(file_path):
        try:
            os.remove(file_path)
        except OSError as rm_err:
            logger.warning(f"Could not remove original {file_path}: {rm_err}")

    logger.info(f"Re-encoded to H.264: {target_path}")
    return target_path


# ── Lisibilité RÉELLE dans un navigateur, et COPIE DE LECTURE (2026-10-06) ─────────────────
# Décision de Fabien : un média que le navigateur ne lit pas reçoit, DÈS SON IMPORT, une copie
# de lecture servie par l'aperçu SEULEMENT ; l'original reste intact pour les traitements (une
# source quasi sans perte ne se dégrade pas pour être regardée). Rangée dans un dossier CACHÉ de
# l'utilisateur (`users/<id>/.preview/…`), au chemin de l'original : l'arbre des fichiers ne
# l'affiche pas, un import PAR DOSSIER ne la ramasse pas comme une entrée de plus.
#
# ⚠ Pourquoi un verdict de plus à côté de `is_browser_compatible_codec` : celui-ci juge au SEUL
# nom du codec. `SEQ08-01.mp4` (card #1034) le passe — `h264` — alors qu'il est un conteneur AVI
# sous une extension `.mp4`, en profil High 4:4:4 Predictive : illisible par Chrome, pour deux
# raisons dont aucune n'est le codec. `ensure_h264` (réencodage EN PLACE, cam_analyzer) garde
# son verdict : le durcir changerait ce qu'il réécrit.

#: Conteneurs que lit `<video>` (noms `format_name` de ffprobe, qui en liste plusieurs).
BROWSER_CONTAINERS: frozenset[str] = frozenset({'mov', 'mp4', 'webm'})
#: Profils H.264 que décodent les navigateurs (les 10 bits, 4:2:2 et 4:4:4 n'y sont pas).
BROWSER_H264_PROFILES: frozenset[str] = frozenset({
    'baseline', 'constrained baseline', 'main', 'high'})
#: Formats de pixels lus partout.
BROWSER_PIX_FMTS: frozenset[str] = frozenset({'yuv420p', 'yuvj420p'})
#: Dossier caché des copies de lecture, à la racine de l'utilisateur.
PLAYBACK_DIR = '.preview'
#: Les fichiers DÉRIVÉS d'un média rangés dans ce dossier, par leur suffixe : la copie de lecture
#: d'une vidéo (`.mp4`) ou d'un audio (`.m4a`, 2026-11-18), et depuis le 2026-10-21 les pics fins
#: de l'onde (`waveform.DENSE_SUFFIX`, ROUTE §F3b). Le balayage des orphelins et l'audit
#: d'intégrité les reconnaissent tous par `original_of_copy`.
DERIVED_SUFFIXES = ('.peaks.json', '.mp4', '.m4a')
#: Et une FAMILLE à clé (2026-11-25) : les pistes automatiques d'un média (`media_marks` — ses
#: plans, demain les parties d'un morceau), un fichier par producteur, `<média>.<clé>.marks.json`.
#: La famille se reconnaît à sa fin, quelle que soit la clé : le balayage et l'audit n'ont à
#: connaître aucun producteur, et un producteur de plus ne demande rien ici.
KEYED_SUFFIX = '.marks.json'
#: Et depuis le 2026-12-24 les RELEVÉS de fond d'un fichier (`file_surveys` — le contenu d'une base
#: de données), `<fichier>.<clé>.survey.json` : même règle, autre famille.
SURVEY_SUFFIX = '.survey.json'
KEYED_SUFFIXES = (KEYED_SUFFIX, SURVEY_SUFFIX)


def keyed_suffix(key: str, family: str = KEYED_SUFFIX) -> str:
    """Le suffixe du fichier dérivé à clé `key` (un identifiant) dans sa famille — pure."""
    key = str(key or '')
    if not key.isidentifier():
        raise ValueError(f"clé de fichier dérivé « {key} » : un identifiant est attendu")
    return f'.{key}{family}'

# ── L'AUDIO : lisible, mais pas toujours POSITIONNABLE (2026-11-18) ───────────────────────────
# Mesuré dans Chromium (le banc `common.audio_seek`, `ui_smoke_audio_seek.py`) : après un
# positionnement, un MP3 à débit variable fait entendre un endroit du fichier jusqu'à 771 ms
# AVANT ce que dit son `currentTime` (un constant ~25 ms) ; un AAC brut (ADTS) et un Vorbis
# flottent de 10 à 25 ms ; un conteneur à index (MP4/M4A, WebM, Ogg-Opus, FLAC, WAV) reste à
# 3 ms au plus. Une partition, une piste, une ligne de temps suivent le TEMPS : un audio qui ne
# tombe pas où il dit fausse tout ce qui le suit. Décision de Fabien (« Ok pour AAC, tous les
# MP3, pas de pansement ») : un format non positionnable reçoit une copie de lecture AAC en M4A
# — la même copie que les vidéos, au même dossier, au même cycle de vie.

#: Les formats audio NON positionnables, `(conteneur ffprobe, codec)` — déclarés UNE fois ici ;
#: le banc nocturne les mesure tous et rougit si la déclaration et la mesure divergent.
SEEK_INEXACT_AUDIO: frozenset = frozenset({('mp3', 'mp3'), ('aac', 'aac'), ('ogg', 'vorbis')})


def seekability(info: Optional[dict]) -> tuple:
    """`(positionnable, raison)` d'un audio décrit par la sonde commune (`media_probe.
    probe_audio_format`) — pure. Sans flux audio lisible : positionnable (rien à copier ; la
    lecture dira son échec comme avant)."""
    if not info:
        return True, ''
    if (info.get('container', ''), info.get('codec', '')) in SEEK_INEXACT_AUDIO:
        return False, f"{info['codec'].upper()} : positionnement inexact"
    return True, ''


def _is_audio(rel: str) -> bool:
    from wama.common.app_registry import AUDIO_EXTENSIONS
    return os.path.splitext(str(rel or ''))[1].lower() in {e.lower() for e in AUDIO_EXTENSIONS}


def playability(info: Optional[dict]) -> tuple:
    """`(lisible, raison)` d'une vidéo décrite par la sonde COMMUNE (`media_probe.
    probe_video_format` — elle vivait ici sous le nom `probe_video` jusqu'au 2026-10-06, homonyme
    de la sonde d'affichage : revérification « rien réinventé ») — pure. HEVC n'est pas compté
    lisible : Chrome ne le lit qu'avec un décodeur matériel, que le serveur ne peut pas savoir."""
    if not info:
        return False, 'aucun flux vidéo lisible'
    if not set(info['container'].split(',')) & BROWSER_CONTAINERS:
        return False, f"conteneur {info['container'] or 'inconnu'}"
    codec = info['codec']
    if codec not in ('h264', 'vp8', 'vp9', 'av1'):
        return False, f'codec {codec or "inconnu"}'
    if codec == 'h264' and info['profile'] not in BROWSER_H264_PROFILES:
        return False, f"profil H.264 {info['profile'] or 'inconnu'}"
    if info['pix_fmt'] and info['pix_fmt'] not in BROWSER_PIX_FMTS:
        return False, f"pixels {info['pix_fmt']}"
    return True, ''


def derived_rel(rel: str, suffix: str) -> str:
    """Le chemin (relatif à MEDIA_ROOT) d'un fichier DÉRIVÉ d'un média — pure. Sous
    `users/<id>/` : `users/<id>/.preview/<reste><suffixe>` ; ailleurs : `.preview/<chemin><suffixe>`."""
    rel = str(rel or '').replace('\\', '/').lstrip('/')
    parts = rel.split('/')
    if len(parts) > 2 and parts[0] == 'users':
        return '/'.join(parts[:2] + [PLAYBACK_DIR] + parts[2:]) + suffix
    return f'{PLAYBACK_DIR}/{rel}{suffix}'


def playback_copy_rel(rel: str) -> str:
    """Le chemin de la copie de lecture d'un média (`derived_rel`) — `.m4a` pour un audio, `.mp4`
    pour une vidéo — pure."""
    return derived_rel(rel, '.m4a' if _is_audio(rel) else '.mp4')


def _absolute(rel: str) -> str:
    from django.conf import settings
    return os.path.join(settings.MEDIA_ROOT, rel)


def _original(rel: str) -> str:
    """Le média dont une copie dérive, à LIRE (`light_inputs.read_path`) — `_absolute` est l'adresse des
    fichiers dérivés, qui s'écrivent et s'effacent."""
    from wama.common.services.light_inputs import read_path
    return read_path(rel)


def playback_copy_for(rel: str) -> str:
    """La copie de lecture À JOUR d'un média (chemin relatif), ou '' — plus ancienne que
    l'original, elle ne vaut plus (l'original a été remplacé)."""
    copy = playback_copy_rel(rel)
    try:
        if os.path.getmtime(_absolute(copy)) >= os.path.getmtime(_original(rel)):
            return copy
    except OSError:
        pass
    return ''


def playback_url(rel: str) -> str:
    """L'adresse qu'un LECTEUR reçoit pour le média `rel` : celle de sa copie de lecture à jour,
    sinon la sienne ; '' sans média. Les traitements et le téléchargement lisent l'original."""
    if not rel:
        return ''
    from django.core.files.storage import default_storage
    try:
        copy = playback_copy_for(rel)
        if copy:
            return default_storage.url(copy)
    except Exception:
        pass
    return default_storage.url(rel)


def audio_copy_args(codec: str) -> list:
    """La recette ffmpeg de la copie de lecture d'un audio : AAC en M4A, index en tête (faststart).
    Un AAC brut garde ses octets (seul le conteneur change) ; un autre codec est réencodé comme le
    son d'une copie vidéo (160 kbit/s). Le banc `common.audio_seek` mesure la copie qu'elle fait."""
    encode = ['-c:a', 'copy'] if codec == 'aac' else ['-c:a', 'aac', '-b:a', '160k']
    return ['-map', '0:a:0', '-vn', *encode, '-movflags', '+faststart']


#: La recette ffmpeg de la copie de lecture d'une vidéo : H.264 High 4:2:0, son AAC, faststart.
VIDEO_COPY_ARGS = ['-map', '0:v:0', '-map', '0:a:0?', '-c:v', 'libx264', '-preset', 'veryfast',
                   '-crf', '20', '-profile:v', 'high', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                   '-b:a', '160k', '-movflags', '+faststart']


def copy_verdict(rel: str, source: str) -> tuple:
    """`(copie à faire, raison, recette ffmpeg)` d'un média présent sur le disque — LA décision,
    une fois pour l'import, le rattrapage et la page qui s'ouvre (2026-11-18) : une vidéo que le
    navigateur ne LIT pas (`playability`), un audio qu'il ne POSITIONNE pas juste
    (`seekability`)."""
    from wama.common.utils.media_probe import content_nature
    if _is_audio(rel) or content_nature(source) == 'audio':       # un `.webm` sans image est un son
        from wama.common.utils.media_probe import probe_audio_format
        info = probe_audio_format(source)
        seekable, reason = seekability(info)
        return (not seekable), reason, audio_copy_args((info or {}).get('codec', ''))
    from wama.common.utils.media_probe import probe_video_format
    playable, reason = playability(probe_video_format(source))
    return (not playable), reason, VIDEO_COPY_ARGS


def make_playback_copy(rel: str, *, timeout: int = 3600) -> str:
    """Crée la copie de lecture d'un média si le navigateur ne le lit pas — ou, pour un audio, ne
    le POSITIONNE pas juste (2026-11-18) — idempotent. Rend le chemin de la copie, ou '' (lisible
    tel quel, ni vidéo ni audio, ou échec : l'original reste servi, rien n'est perdu). Même
    résolution et même cadence que l'original : les détections dessinées sur l'aperçu tombent au
    même endroit ; même début qu'un audio (mesuré : décodée, la copie tombe sur l'échantillon de
    l'original)."""
    if playback_copy_for(rel):
        return playback_copy_rel(rel)
    source = _original(rel)
    if not os.path.isfile(source):
        return ''
    needed, reason, recipe = copy_verdict(rel, source)
    if not needed:
        return ''
    copy = playback_copy_rel(rel)
    target = _absolute(copy)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if not _transcode(source, target, recipe, timeout=timeout):
        return ''
    logger.info(f"[lecture] copie de lecture de {rel} ({reason}) → {copy}")
    note_derived(rel, copy, 'playback')
    return copy


def note_derived(rel: str, copy: str, gesture: str) -> None:
    """La FILIATION d'un fichier dérivé (`ROUTE §10.7.17`, marche ② — 2026-12-26) : `copy` est tiré du
    média `rel`. Ses deux écrivains l'appellent : la copie de lecture (ci-dessus) et tout fait rangé en
    JSON (`derived_json.DerivedJson.store` — onde, pistes automatiques, relevés). Une trace : ne lève
    jamais."""
    try:
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        lineage.record(None, relation=LineageLink.RELATION_PREVIEW, derived_path=copy,
                       path=str(rel or '').replace('\\', '/').lstrip('/'), gesture=f'preview.{gesture}')
    except Exception as exc:
        logger.debug(f"[lecture] filiation de {copy} non écrite : {exc}")


def _forget_derived(copies) -> None:
    try:
        from wama.common.services import lineage
        lineage.forget_files(copies)
    except Exception as exc:
        logger.debug(f"[lecture] filiation non oubliée : {exc}")


def derived_files(rel: str) -> list:
    """Les fichiers dérivés d'un média présents sur le disque (relatifs à MEDIA_ROOT) : sa copie de
    lecture, son onde, ses pistes automatiques et ses relevés. UNE énumération pour les retirer
    (`drop_playback_copy`), les déplacer (`move_derived`) et les dire (`lineage.of_file`)."""
    import glob
    rel = str(rel or '').replace('\\', '/').lstrip('/')
    if not rel:
        return []
    stem = derived_rel(rel, '')
    keyed = [stem + path[len(_absolute(stem)):].replace('\\', '/') for family in KEYED_SUFFIXES
             for path in glob.glob(f'{glob.escape(_absolute(stem))}.*{family}')]
    # Un voisin dont le nom PROLONGE celui-ci (`a.wav` et `a.wav.bis.wav`) répond au même motif.
    return [copy for copy in [stem + suffix for suffix in DERIVED_SUFFIXES] + sorted(keyed)
            if os.path.isfile(_absolute(copy)) and original_of_copy(copy) == rel]


def move_derived(old: str, new: str, *, folder: bool = False) -> int:
    """Le média (ou le dossier) `old` est devenu `new` : ce qui en est tiré le SUIT, fichiers et liens de
    filiation (2026-12-26 — un média renommé perdait sa copie de lecture, son onde et ses pistes, toutes
    à recalculer ; le balayage effaçait les anciennes). Appelé par `file_references.repoint`, après le
    déplacement. Un `old` encore en place garde les siens. Un fichier qui ne se déplace pas reste, et
    sera balayé. Rend combien ont suivi ; ne lève jamais."""
    from wama.common.services import lineage
    old, new = (str(p or '').replace('\\', '/').strip('/') for p in (old, new))
    if not old or not new or old == new or os.path.lexists(_absolute(old)):
        return 0
    before, after = derived_rel(old, ''), derived_rel(new, '')
    if folder:
        top = _absolute(before)
        copies = [before + os.path.join(where, name)[len(top):].replace('\\', '/')
                  for where, _dirs, names in os.walk(top) for name in names]
    else:
        copies = derived_files(old)
    moved = 0
    for copy in copies:
        target = after + copy[len(before):]
        try:
            os.makedirs(os.path.dirname(_absolute(target)), exist_ok=True)
            os.replace(_absolute(copy), _absolute(target))
        except OSError as exc:
            logger.warning(f"[lecture] {copy} n'a pas suivi son média : {exc}")
            continue
        moved += 1
        try:
            lineage.follow(copy, target)
        except Exception as exc:
            logger.debug(f"[lecture] filiation de {copy} non suivie : {exc}")
    return moved


def drop_playback_copy(rel: str) -> bool:
    """Retire les fichiers DÉRIVÉS d'un média — sa copie de lecture et, depuis le 2026-10-21, ses
    pics fins (`DERIVED_SUFFIXES`) : l'original part, ce qu'on en tirait aussi. Rend True si l'un
    d'eux a été retiré. Ne lève jamais."""
    removed = []
    for copy in derived_files(rel):
        try:
            os.remove(_absolute(copy))
            removed.append(copy)
        except OSError:
            pass
    if removed:
        _forget_derived(removed)
    return bool(removed)


def original_of_copy(copy_rel: str) -> str:
    """L'original (chemin relatif) d'un fichier dérivé — l'inverse de `derived_rel`, pour chacun
    des `DERIVED_SUFFIXES` ; '' pour tout autre fichier."""
    copy_rel = str(copy_rel or '').replace('\\', '/')
    family = next((f for f in KEYED_SUFFIXES if copy_rel.endswith(f)), '')
    if family:
        # `<média>.<clé>.marks.json` : la clé part avec le suffixe de la famille.
        stem, dot, key = copy_rel[:-len(family)].rpartition('.')
        if not dot or not key.isidentifier():
            return ''
    else:
        suffix = next((s for s in DERIVED_SUFFIXES if copy_rel.endswith(s)), '')
        if not suffix:
            return ''
        stem = copy_rel[:-len(suffix)]
    parts = stem.split('/')
    if len(parts) > 3 and parts[0] == 'users' and parts[2] == PLAYBACK_DIR:
        return '/'.join(parts[:2] + parts[3:])
    if parts and parts[0] == PLAYBACK_DIR:
        return '/'.join(parts[1:])
    return ''


def sweep_orphan_playback_copies(dry_run: bool = False) -> dict:
    """Retire les fichiers dérivés (copies de lecture, pics fins) dont l'original n'existe plus, ou
    qui ne dérivent d'aucun (`original_of_copy` vide) — quel que soit le geste qui
    l'a fait partir (retrait, arbre des fichiers, rétention, dossier vidé à la main). Une copie
    orpheline n'est de toute façon jamais servie (`playback_copy_for` lit l'original) : ce
    balayage ne rend que la place. L'entrée d'une card déposée (`light_inputs`) existe toujours, dans le
    dossier connecté : ses fichiers dérivés restent. Rend `{'seen', 'removed'}`."""
    from django.conf import settings

    from wama.common.services.light_inputs import in_folder_only
    root = str(settings.MEDIA_ROOT)
    roots = [os.path.join(root, PLAYBACK_DIR)]
    users = os.path.join(root, 'users')
    if os.path.isdir(users):
        roots += [os.path.join(users, u, PLAYBACK_DIR) for u in os.listdir(users)]
    seen = removed = 0
    gone = []
    for top in roots:
        if not os.path.isdir(top):
            continue
        for folder, _dirs, files in os.walk(top):
            for name in files:
                path = os.path.join(folder, name)
                copy = os.path.relpath(path, root).replace('\\', '/')
                seen += 1
                original = original_of_copy(copy)
                if original and (os.path.isfile(_absolute(original)) or in_folder_only(original)):
                    continue
                if not dry_run:
                    try:
                        os.remove(path)
                    except OSError:
                        continue
                    gone.append(copy)
                removed += 1
    if gone:
        _forget_derived(gone)
    return {'seen': seen, 'removed': removed}


#: Extensions vidéo d'après le vocabulaire média COMMUN (`app_registry.VIDEO_EXTENSIONS`).
def _video_extensions() -> frozenset:
    from wama.common.app_registry import VIDEO_EXTENSIONS
    return frozenset(e.lower() for e in VIDEO_EXTENSIONS)


def _copied_extensions() -> frozenset:
    """Les extensions dont un fichier peut recevoir une copie de lecture : vidéo et, depuis le
    2026-11-18, audio (vocabulaire média COMMUN, `app_registry`)."""
    from wama.common.app_registry import AUDIO_EXTENSIONS
    return _video_extensions() | frozenset(e.lower() for e in AUDIO_EXTENSIONS)


def schedule_playback_copy(rel: str) -> bool:
    """Met en file la copie de lecture d'un média vidéo ou audio, UNE fois par version du fichier
    (chemin, taille, date) : le récepteur passe à chaque enregistrement de la card, la file ne voit
    que le premier. Rend True si une tâche part (la tâche juge : un média lisible et positionnable
    n'en reçoit pas). Ne lève jamais : un import n'échoue pas pour un aperçu."""
    rel = str(rel or '').replace('\\', '/')
    if not rel or os.path.splitext(rel)[1].lower() not in _copied_extensions():
        return False
    if f'/{PLAYBACK_DIR}/' in f'/{rel}':
        return False                              # une copie de lecture n'en reçoit pas
    try:
        stat = os.stat(_original(rel))
    except OSError:
        return False
    try:
        from django.core.cache import cache
        from django.db import transaction

        from wama.common.tasks import make_playback_copy_task
        if not cache.add(f'playback:{rel}:{stat.st_size}:{int(stat.st_mtime)}', 1, 30 * 86400):
            return False
        transaction.on_commit(lambda: make_playback_copy_task.delay(rel))
        return True
    except Exception as exc:
        logger.debug(f"[lecture] mise en file ignorée pour {rel} : {exc}")
        return False


#: Une page qui trouve la copie absente la redemande au plus une fois par fenêtre : la tâche est
#: idempotente, mais une file ne se remplit pas d'ouvertures de page.
PAGE_REQUEST_TTL = 900


def playback_state(rel: str):
    """Ce qu'une page doit DIRE de la lecture d'un média qu'elle montre (2026-11-16, Fabien : « on
    informe bien l'utilisateur de ce qu'il se passe en cas de vidéo illisible, et on le prévient
    que la copie de lecture se génère ») — None quand rien n'est à dire (ni vidéo ni audio, lisible
    et positionnable tel quel, ou sa copie à jour existe) ; sinon `{'playback': 'preparing',
    'reason'}` après avoir REMIS la copie en file (la mise en file de l'import est dédoublonnée
    trente jours : une copie qui a échoué ne se referait jamais d'elle-même). Un audio non
    positionnable suit le même cycle depuis le 2026-11-18 (`copy_verdict`). Ne lève jamais."""
    rel = str(rel or '').replace('\\', '/')
    try:
        if not rel or os.path.splitext(rel)[1].lower() not in _copied_extensions():
            return None
        if f'/{PLAYBACK_DIR}/' in f'/{rel}' or playback_copy_for(rel):
            return None
        source = _original(rel)
        if not os.path.isfile(source):
            return None
        needed, reason, _recipe = copy_verdict(rel, source)
        if not needed:
            return None
        from django.core.cache import cache

        from wama.common.tasks import make_playback_copy_task
        if cache.add(f'playback_page:{rel}', 1, PAGE_REQUEST_TTL):
            make_playback_copy_task.delay(rel)
        return {'playback': 'preparing', 'reason': reason}
    except Exception as exc:
        logger.debug(f"[lecture] état de la copie de {rel} illisible : {exc}")
        return None


def backfill_playback_copies(dry_run: bool = False, audio_only: bool = False) -> dict:
    """Le RATTRAPAGE : les médias que des cards portaient AVANT le récepteur (aucun import ne
    repassera dessus) — vidéos, et depuis le 2026-11-18 audios. Parcourt les champs fichier de
    toutes les cards et met en file une copie par média — la tâche décide (lisible et
    positionnable tel quel : rien). `audio_only` : les audios seuls. En essai (`dry_run`), rien ne
    part : le compte dit aussi les audios NON positionnables présents sur le disque et ceux qui ont
    déjà leur copie (`audio_to_copy`, `audio_copied`). Rend `{'videos', 'audios', 'queued', …}`."""
    from wama.common.utils.file_references import EXCLUDED_MODELS, file_field_models
    videos, audios, queued = set(), set(), 0
    video_ext = _video_extensions()
    extensions = _copied_extensions()
    for model, fields in file_field_models():
        if model._meta.label in EXCLUDED_MODELS:
            continue
        for field in fields:
            names = (model.objects.exclude(**{field.name: ''})
                     .values_list(field.name, flat=True).distinct())
            for name in names:
                ext = os.path.splitext(name or '')[1].lower()
                if name and ext in extensions and f'/{PLAYBACK_DIR}/' not in f'/{name}':
                    (videos if ext in video_ext else audios).add(name)
    wanted = sorted(audios) if audio_only else sorted(videos | audios)
    out = {'videos': 0 if audio_only else len(videos), 'audios': len(audios)}
    if dry_run:
        on_disk = [n for n in sorted(audios) if os.path.isfile(_absolute(n))]
        to_copy = [n for n in on_disk if copy_verdict(n, _absolute(n))[0]]
        out.update(audio_on_disk=len(on_disk), audio_to_copy=len(to_copy),
                   audio_copied=sum(1 for n in to_copy if playback_copy_for(n)))
    for name in wanted:
        if not dry_run and schedule_playback_copy(name):
            queued += 1
    out['queued'] = queued
    return out


_connected = []


def _on_saved(sender, instance, created, update_fields=None, **kwargs):
    """Récepteur `post_save` : toute vidéo qu'une card PORTE (champ fichier) a sa copie de
    lecture si le navigateur ne la lit pas — quelle que soit la voie d'import (téléversement,
    désignation dans l'arbre, dossier connecté, lot). Un enregistrement qui ne touche pas aux
    champs fichier (progression, statut : `update_fields`) est ignoré."""
    fields = _FILE_FIELDS.get(sender) or ()
    if update_fields is not None and not (set(update_fields) & {f.name for f in fields}):
        return
    from .file_surveys import schedule_on_arrival as schedule_surveys
    from .media_marks import schedule_on_arrival
    for field in fields:
        name = getattr(getattr(instance, field.name, None), 'name', '') or ''
        if name:
            schedule_playback_copy(name)
            # Son ONDE, quand le navigateur ne la dessinera pas lui-même (2026-12-03) : prête à la
            # première ouverture de l'aperçu, au lieu d'être demandée par elle.
            schedule_wave_on_arrival(name)
            # Et ses PISTES AUTOMATIQUES (2026-11-26, Fabien : « on analyse à l'ajout de la card »,
            # un média généré « dès qu'il est généré ») : le même récepteur, la même voie
            # d'arrivée — une entrée déposée comme un résultat rendu.
            schedule_on_arrival(name, sender._meta.app_label)
            # Et ses RELEVÉS (2026-12-24, `file_surveys`) : ce qu'un monde lit d'un fichier de sa
            # nature sans tenir la requête — le contenu d'une base de données.
            schedule_surveys(name)


def schedule_wave_on_arrival(rel: str) -> bool:
    """Met en file les pics fins d'un AUDIO trop lourd pour le navigateur, dès qu'une card le porte
    (`preview_utils.needs_server_peaks`, `waveform.schedule_dense_peaks`) — les autres n'en ont pas
    besoin pour leur aperçu. Rend True si une tâche part. Ne lève jamais."""
    try:
        from wama.common.utils.media_probe import content_nature
        from wama.common.utils.preview_utils import needs_server_peaks
        if f'/{PLAYBACK_DIR}/' in f'/{rel}' or not needs_server_peaks(rel):
            return False
        from wama.common.utils.waveform import schedule_dense_peaks
        return content_nature(_original(rel)) == 'audio' and schedule_dense_peaks(rel)
    except Exception as exc:
        logger.debug(f"[lecture] onde non mise en file pour {rel} : {exc}")
        return False


_FILE_FIELDS: dict = {}


def register_playback_copy_receivers():
    """Branche le récepteur sur tout modèle à champ fichier (le recensement COMMUN,
    `file_references.file_field_models`). Appelé depuis `CommonConfig.ready()`."""
    from django.db.models.signals import post_save

    from wama.common.utils.file_references import EXCLUDED_MODELS, file_field_models
    for model, fields in file_field_models():
        if model._meta.label in EXCLUDED_MODELS or model in _connected:
            continue
        _FILE_FIELDS[model] = fields
        post_save.connect(_on_saved, sender=model, dispatch_uid=f'playback_copy:{model._meta.label}')
        _connected.append(model)
