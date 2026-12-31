"""
Décodage audio robuste pour WAMA (WSL où torchcodec/torchaudio est cassé).

Problème : dans `venv_linux`, `torchcodec` ne s'importe pas (mismatch ABI torch 2.9.1)
et `torchaudio.load` passe désormais par torchcodec → cassé lui aussi. `soundfile`
(libsndfile) décode WAV/FLAC/OGG mais **PAS** l'AAC/m4a/mp3. Résultat : tout code qui
compte sur torchaudio/torchcodec pour décoder un média compressé échoue.

Ce module fournit un décodage **multi-format** sans torchaudio/torchcodec, via une
chaîne de repli : soundfile → faster-whisper (PyAV) → ffmpeg (binaire). PyAV gère tout
ce que gère ffmpeg (m4a/mp3/aac/…) — c'est le même décodeur que faster-whisper utilise
déjà pour transcrire.

Voir `memory/reference_torchcodec_broken.md`. Dépendances : numpy (+ soundfile et/ou
faster-whisper et/ou ffmpeg selon le format). Pas de dépendance torch.
"""

import functools
import logging
import os
import subprocess

logger = logging.getLogger(__name__)


def decode_audio(path, target_sr: int = 16000, mono: bool = True):
    """
    Décode un fichier audio en (ndarray float32, sample_rate), robuste aux formats
    compressés (m4a/aac/mp3) là où soundfile et torchaudio échouent.

    Args:
        path:      Chemin du fichier audio.
        target_sr: Fréquence cible pour les replis PyAV/ffmpeg (soundfile conserve la
                   fréquence native du fichier).
        mono:      True → tableau 1-D mono ; False → (channels, time).

    Returns:
        (numpy.ndarray float32, sample_rate:int).
        - Branche soundfile : fréquence et canaux **natifs** (downmix mono si `mono`).
        - Branches PyAV/ffmpeg : ré-échantillonné à `target_sr`, mono.

    Raises:
        RuntimeError si aucun décodeur n'aboutit.
    """
    import numpy as np

    # 1) soundfile — sans FFmpeg, lit WAV/FLAC/OGG nativement (PAS l'AAC/m4a/mp3).
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype='float32', always_2d=True)  # (time, channels)
        arr = data.mean(axis=1) if mono else data.T                # mono 1-D ou (channels, time)
        return np.ascontiguousarray(arr), sr
    except Exception as e_sf:
        logger.debug(f"[audio_decode] soundfile failed: {e_sf}, trying faster-whisper")

    # 2) faster-whisper (PyAV) — gère m4a/mp3/aac, ré-échantillonne à target_sr, mono.
    try:
        from faster_whisper.audio import decode_audio as _fw_decode
        arr = _fw_decode(path, sampling_rate=target_sr)  # float32 mono (time,)
        if not mono:
            arr = arr[None, :]
        return np.ascontiguousarray(arr), target_sr
    except Exception as e_fw:
        logger.debug(f"[audio_decode] faster-whisper decode failed: {e_fw}, trying ffmpeg")

    # 3) ffmpeg (binaire) — dernier recours, décode en PCM float32 mono @ target_sr.
    #    Via le résolveur commun (ffmpeg WSL2 peu fiable → override FFMPEG_BINARY possible,
    #    y compris un ffmpeg.exe Windows ; adapt_path adapte alors le chemin /mnt → C:\).
    try:
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
        _ff = get_ffmpeg_exe()
        proc = subprocess.run(
            [_ff, '-nostdin', '-threads', '0', '-i', adapt_path_for_ffmpeg(str(path), _ff),
             '-f', 'f32le', '-ac', '1', '-ar', str(target_sr), '-'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True,
        )
        arr = np.frombuffer(proc.stdout, dtype=np.float32)
        if not mono:
            arr = arr[None, :]
        return np.ascontiguousarray(arr), target_sr
    except Exception as e_ff:
        logger.warning(f"[audio_decode] ffmpeg decode failed: {e_ff}")

    raise RuntimeError(f"[audio_decode] aucun décodeur n'a pu lire : {path}")


def decode_stereo(path, target_sr: int = 44100):
    """`((2, time) float32, target_sr)` — un mélange qu'on RECOMPOSE garde ses deux canaux
    (2026-11-16, refusion des pistes séparées : `decode_audio` rend un mp3 en mono). WAV/FLAC/OGG
    par soundfile, ré-échantillonnés canal par canal ; le reste (mp3, m4a…) par ffmpeg en stéréo.
    Un mono est dupliqué, au-delà de deux canaux les deux premiers sont gardés."""
    import numpy as np
    try:
        import soundfile as sf
        data, sr = sf.read(path, dtype='float32', always_2d=True)       # (time, channels)
        channels = data.T
    except Exception as e_sf:
        logger.debug(f"[audio_decode] soundfile failed: {e_sf}, trying ffmpeg (stereo)")
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
        _ff = get_ffmpeg_exe()
        proc = subprocess.run(
            [_ff, '-nostdin', '-threads', '0', '-i', adapt_path_for_ffmpeg(str(path), _ff),
             '-f', 'f32le', '-ac', '2', '-ar', str(target_sr), '-'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
        flat = np.frombuffer(proc.stdout, dtype=np.float32)
        return np.ascontiguousarray(flat[:len(flat) // 2 * 2].reshape(-1, 2).T), target_sr
    if sr != target_sr:
        channels = np.stack([resample(c, sr, target_sr) for c in channels])
    if channels.shape[0] == 1:
        channels = np.repeat(channels, 2, axis=0)
    return np.ascontiguousarray(channels[:2], dtype=np.float32), target_sr


def resample(samples, rate: int, target_sr: int):
    """Échantillons mono → float32 à `target_sr` (polyphase, scipy) ; inchangés s'ils y sont."""
    from math import gcd

    import numpy as np
    samples = np.asarray(samples, dtype=np.float32)
    if int(rate) == int(target_sr):
        return samples
    from scipy.signal import resample_poly
    g = gcd(int(target_sr), int(rate))
    return resample_poly(samples, int(target_sr) // g, int(rate) // g).astype(np.float32)


def decode_audio_at(path, target_sr: int = 16000):
    """(mono float32 à `target_sr` GARANTI, `target_sr`) — ce qu'attend un modèle de parole.

    `decode_audio` laisse un WAV/FLAC à sa fréquence NATIVE (branche soundfile). Trois
    consommateurs rééchantillonnaient chacun à leur façon (NeMo, Qwen3-ASR, le banc
    `asr_eval_corpus`), et deux backends neufs l'ont oublié le 2026-10-01 : Kyutai a « entendu »
    un 16 kHz pris pour du 24 kHz, accéléré de moitié. Ce geste-là est unique, ici."""
    arr, sr = decode_audio(path, target_sr=target_sr, mono=True)
    return resample(arr, sr, target_sr), int(target_sr)


def transcode_to_wav(path, out_path, target_sr: int = 16000):
    """
    Réécrit un média en WAV PCM 16 bits mono à `target_sr`, via ffmpeg — rend `out_path`.

    Pour ce qui exige un FICHIER lisible partout (soundfile, un fournisseur distant qui
    n'accepte que wav/mp3) là où `decode_audio` rend un tableau en mémoire. 16 kHz mono est ce
    qu'un modèle de parole consomme de toute façon : rien de ce qu'il entend n'est perdu.
    `target_sr=None` garde la fréquence D'ORIGINE — ce que veut un fichier RANGÉ (une voix de
    clonage en médiathèque : le moteur qui la lira rééchantillonne à SON besoin, pas au nôtre).

    Raises:
        subprocess.CalledProcessError si ffmpeg échoue.
    """
    from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
    _ff = get_ffmpeg_exe()
    rate = ['-ar', str(target_sr)] if target_sr else []
    subprocess.run(
        [_ff, '-nostdin', '-y', '-i', adapt_path_for_ffmpeg(str(path), _ff),
         '-ac', '1', *rate, '-c:a', 'pcm_s16le',
         adapt_path_for_ffmpeg(str(out_path), _ff)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
    )
    return str(out_path)


def probe_duration_seconds(path):
    """
    Durée d'un média en secondes via ffprobe — SANS décoder (coût négligeable).

    Renvoie float, ou None si la sonde échoue (l'appelant peut alors estimer la durée
    autrement, ex. via le dernier segment ASR). Réutilisable par toute app.
    """
    try:
        from wama.common.utils.ffmpeg_utils import get_ffprobe_exe, adapt_path_for_ffmpeg
        exe = get_ffprobe_exe()
        out = subprocess.run(
            [exe, '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=noprint_wrappers=1:nokey=1', adapt_path_for_ffmpeg(str(path), exe)],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, text=True,
        )
        return float(out.stdout.strip())
    except Exception as e:
        logger.debug(f"[audio_decode] probe_duration_seconds failed: {e}")
        return None


def decode_window(path, target_sr: int = 16000, start_s: float = 0.0,
                  duration_s=None, mono: bool = True, on_axis: bool = False):
    """
    Décode UNE FENÊTRE [start_s, start_s+duration_s] d'un média en (ndarray float32, sr),
    via ffmpeg (seek en entrée `-ss` avant `-i` = rapide sur gros fichiers).

    Permet de traiter un long média **sans jamais le charger entièrement en mémoire**
    (RAM bornée à ~une fenêtre) — indispensable là où le décodage complet d'un 2h+
    fait exploser la RAM (torchcodec cassé → pas de décodage streamé natif). Réutilisable
    par toute app (diarisation par tranches, prévisualisation, extraction de segment…).

    Args:
        start_s:     début de la fenêtre (s). duration_s: durée (s) ou None (jusqu'à la fin).
        mono:        True → 1-D mono ; False → (1, time).
        on_axis:     True → l'échantillon 0 est l'instant `start_s` du MÉDIA : le son d'une vidéo qui commence après son
                     image est précédé de son silence, comme dans la coupe (`media_cut.SILENT_START`) — ce que
                     veut qui compare des INSTANTS (`sound_sync`, 2026-12-31).
    """
    import numpy as np
    from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
    from wama.common.utils.media_cut import SILENT_START, range_input
    _ff = get_ffmpeg_exe()
    # La fenêtre s'ouvre comme une plage de la coupe (`media_cut.range_input`, revérification du
    # 2026-12-14) : un peu AVANT elle — ouverte pile à son début, un son compressé en perdait les
    # premiers échantillons. Rééchantillonnée PUIS taillée, et sa durée comptée en sortie : le
    # rééchantillonneur ne voit ni début ni fin de flux aux bords de la fenêtre (mesuré : tailler
    # avant lui écartait la fin de la fenêtre du fichier entier, jusqu'à 0,09).
    start = max(0.0, float(start_s or 0.0))
    opening, opened = range_input(adapt_path_for_ffmpeg(str(path), _ff), start, threads=0)
    cmd = [_ff, '-nostdin', *opening]
    filters = [SILENT_START] if on_axis else []
    if start > opened:
        filters += [f'aresample={target_sr}', f'atrim=start={start - opened:.6f}', 'asetpts=PTS-STARTPTS']
    if filters:
        cmd += ['-af', ','.join(filters)]
    if duration_s is not None:
        cmd += ['-t', f'{float(duration_s):.6f}']
    cmd += ['-f', 'f32le', '-ac', '1', '-ar', str(target_sr), '-']
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    arr = np.frombuffer(proc.stdout, dtype=np.float32)
    if not mono:
        arr = arr[None, :]
    return np.ascontiguousarray(arr), target_sr


def decode_kept(path, target_sr: int, kept, channels: int = 1):
    """Ce que la card GARDE d'un média (`kept` : `[[début, fin], …]`, secondes de la source — la
    coupe, `TaskContext.kept_ranges`), décodé bout à bout en `(canaux, temps)` float32 à
    `target_sr` — en mémoire, aucun fichier (`ROUTE §10.7.14 ⑱`). UN passage ffmpeg, le même
    graphe que la conversion coupée (`media_cut.cut_graph`) : chaque plage lue depuis son propre
    début (jamais depuis 0), taillée à l'échantillon puis mise à la suite. Pour un moteur qui lit
    un tableau ; un média long se lit plutôt par fenêtres (`decode_window`) dans chaque plage."""
    import numpy as np
    from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
    from wama.common.utils.media_cut import cut_graph
    _ff = get_ffmpeg_exe()
    channels = max(1, int(channels or 1))
    cmd = [_ff, '-nostdin', *cut_graph(adapt_path_for_ffmpeg(str(path), _ff), kept,
                                       video=False, audio=True),
           '-f', 'f32le', '-ac', str(channels), '-ar', str(target_sr), '-']
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    flat = np.frombuffer(proc.stdout, dtype=np.float32)
    frames = len(flat) // channels
    return np.ascontiguousarray(flat[:frames * channels].reshape(frames, channels).T)


def decode_used(path, target_sr: int, kept=None, *, mono: bool = True):
    """Le son qu'une card EMPLOIE d'un fichier, `(signal float32, fréquence)` — la lecture d'un
    moteur qui reçoit le FICHIER SOURCE et la coupe en POINTAGES (`kept` : `[[début, fin], …]`,
    secondes de la source, `TaskContext.kept_ranges`) : ses plages bout à bout, décodées en
    mémoire (`decode_kept`), aucun fichier — `ROUTE §10.7.14 ⑱`, la coupe reste virtuelle jusqu'au
    moteur. Sans coupe, le fichier entier.

    `mono` : tableau à une dimension, à `target_sr` GARANTI (`decode_audio_at`, ce qu'attend un
    modèle). Sinon `(canaux, temps)` aux canaux d'origine : sous une coupe à `target_sr` ; sans
    coupe tel que `decode_audio` le rend (fréquence native par soundfile — la fréquence rendue fait
    foi, le moteur rééchantillonne à son besoin)."""
    if not kept:
        if mono:
            return decode_audio_at(path, target_sr)
        return decode_audio(path, target_sr=target_sr, mono=False)
    if mono:
        return decode_kept(path, target_sr, kept, channels=1)[0], int(target_sr)
    _rate, channels = native_audio(path)
    return decode_kept(path, target_sr, kept, channels=channels), int(target_sr)


def native_audio(path) -> tuple:
    """`(fréquence, canaux)` d'origine du son de `path` — ce qu'un moteur décode sous une coupe pour
    ne rien perdre (`decode_kept` à la fréquence du fichier) — ou le REFUS dit, une seule fois pour
    tous : une coupe ne se décode pas sur une fréquence devinée (`ROUTE §10.7.14 ⑱`)."""
    from wama.common.utils.media_probe import probe_audio
    probe = probe_audio(path)
    rate, channels = probe.get('sample_rate'), probe.get('channels')
    if not rate or not channels:
        raise ValueError("La fréquence ou les canaux du son sont illisibles : sa coupe ne peut "
                         "pas se décoder.")
    return int(rate), int(channels)


def write_kept(path, kept, dest, rate: int = None, channels: int = None,
               timeout: float = None, codec: str = 'pcm_s16le') -> str:
    """Le son de `path` écrit en WAV à `dest` — ce que la card en GARDE (`kept`, sa coupe), bout à
    bout, ou tout le son sans coupe (`kept` vide) — de fichier à fichier, par ffmpeg : rien en
    mémoire, quelle que soit la durée. À la fréquence et aux canaux d'origine, sauf `rate` /
    `channels` demandés (le 16 kHz mono d'un moteur de parole). Pour un moteur qui ne lit qu'un
    FICHIER (un sous-processus, un son envoyé au navigateur, le contrat des moteurs de
    transcription) — le seul cas où la coupe s'écrit : une COPIE DE LECTURE (Fabien, 2026-12-21 :
    aucune copie dans WAMA, sauf celle d'un fichier qu'un moteur ne peut pas lire tel quel), donc
    `dest` est TOUJOURS dans le dossier de travail commun (`work_dir.work_dir` : hors de `media/`,
    retiré à la sortie du bloc, même sur erreur — garde `tests_media_marks`). Un échec d'ffmpeg lève (`CalledProcessError`, `TimeoutExpired` au-delà
    de `timeout` secondes), il ne rend jamais un fichier vide.

    `codec` : 16 bits par défaut (ce que lit un moteur de parole) ; `pcm_f32le` pour un son qui
    repasse par un modèle puis par la porte de restauration (`audio_enhancement_base.windowed`) —
    rien n'y est requantifié, comme dans `split_channels`, et le WAV passe en RF64 au-delà de
    4 Go."""
    from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
    from wama.common.utils.media_cut import cut_graph
    _ff = get_ffmpeg_exe()
    source = adapt_path_for_ffmpeg(str(path), _ff)
    pick = (cut_graph(source, kept, video=False, audio=True) if kept
            else ['-threads', '0', '-i', source])
    cmd = [_ff, '-nostdin', '-y', '-v', 'error', *pick, '-vn', '-acodec', codec]
    if codec != 'pcm_s16le':
        cmd += ['-rf64', 'auto']
    if rate:
        cmd += ['-ar', str(int(rate))]
    if channels:
        cmd += ['-ac', str(int(channels))]
    subprocess.run([*cmd, adapt_path_for_ffmpeg(str(dest), _ff)], stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE, check=True, timeout=timeout)
    return str(dest)


def split_channels(path, folder) -> list:
    """Chaque canal du son de `path` écrit à part, en WAV mono, à la fréquence d'origine et en
    flottants 32 bits (rien n'est requantifié), dans `folder` — UN passage ffmpeg, de fichier à
    fichier : rien en mémoire, quelle que soit la durée. Rend les chemins dans l'ordre des canaux.

    Pour un modèle qui ne travaille qu'en MONO (débruiteur, isolateur de voix) : il traite chaque
    canal, `merge_channels` les recompose, et le son rendu garde les canaux de sa source. Écrit le
    2026-12-14 : la restauration réduisait un son stéréo à un canal (`audio_enhancement_base`).
    Le temps de chaque canal est celui de la source : une coupe (`kept`) s'y applique telle quelle."""
    from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
    from wama.common.utils.media_probe import probe_audio
    channels = int(probe_audio(str(path)).get('channels') or 0)
    if channels < 1:
        raise ValueError(f"Les canaux du son sont illisibles : {os.path.basename(str(path))}")
    _ff = get_ffmpeg_exe()
    graph = (f'[0:a:0]asplit={channels}' + ''.join(f'[a{i}]' for i in range(channels))
             + ''.join(f';[a{i}]pan=mono|c0=c{i}[c{i}]' for i in range(channels)))
    paths = [os.path.join(str(folder), f'channel_{i}.wav') for i in range(channels)]
    cmd = [_ff, '-nostdin', '-y', '-v', 'error', '-i', adapt_path_for_ffmpeg(str(path), _ff),
           '-filter_complex', graph]
    for i, dest in enumerate(paths):
        # `-rf64 auto` : au-delà de 4 Go (six heures à 48 kHz), un WAV ordinaire ne tient plus.
        cmd += ['-map', f'[c{i}]', '-c:a', 'pcm_f32le', '-rf64', 'auto',
                adapt_path_for_ffmpeg(dest, _ff)]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return paths


def per_channel(path, folder, run, progress_callback=None) -> list:
    """Les canaux de `path` passés UN À UN à `run(canal, index, rappel)` — `canal` : le chemin du
    WAV mono de ce canal (`split_channels`, dans `folder`) ; `rappel(pourcentage)` : la progression
    de ce canal, ramenée à sa part du tout. Rend les résultats de `run`, dans l'ordre des canaux.

    LE geste d'un modèle MONO sur un son de plusieurs canaux (2026-12-14) : la restauration audio
    (`audio_enhancement_base.restore_audio`) et la séparation de SAM Audio rendaient un son stéréo
    en mono. L'appelant recompose ensuite ce que `run` a écrit (`merge_channels`)."""
    inputs = split_channels(path, folder)
    results = []
    for index, source in enumerate(inputs):
        def step(percent, index=index):
            if progress_callback:
                progress_callback(int((index * 100 + percent) / len(inputs)))
        results.append(run(source, index, step))
    return results


#: Le recouvrement de deux fenêtres voisines de `per_window`, en secondes : la zone où le son rendu
#: passe de l'une à l'autre en fondu enchaîné — chaque moteur voit le contexte de part et d'autre.
WINDOW_OVERLAP_SECONDS = 1.0


def per_window(path, dest, folder, window_s: float, run, progress_callback=None,
               overlap_s: float = WINDOW_OVERLAP_SECONDS) -> str:
    """Le son MONO de `path` passé à `run(fenêtre, sortie, rappel)` par FENÊTRES de `window_s`
    secondes qui se recouvrent de `overlap_s`, puis recomposé en UN son écrit à `dest` (WAV en
    flottants, à la fréquence que rend `run`), en fondu enchaîné sur chaque recouvrement. Un son qui
    tient dans une fenêtre passe tel quel. Rend `dest`.

    `fenêtre` : un WAV mono à la fréquence de la source, écrit dans `folder` ; `sortie` : où `run`
    écrit son rendu ; `rappel(pourcentage)` : sa progression, ramenée à sa part du tout. Rien ne
    tient en mémoire plus d'une fenêtre : la source se lit par `decode_window`, le rendu s'écrit au
    fil des fenêtres.

    LE geste d'un modèle qui ne sait traiter qu'une DURÉE bornée d'un bloc (2026-12-16, décision de
    Fabien) — le pendant de `per_channel` pour le temps. Vécu : MossFormer2_SE_48K décodait la card
    d'un seul bloc, et 90 s ont saturé les 24 Go de la carte ; sa mémoire croît avec la durée
    (mesuré sur CPU : 1,5 Go pour 5 s, 6,2 Go pour 20 s, 9,1 Go pour 30 s)."""
    import math

    import numpy as np
    import soundfile as sf

    from wama.common.utils.media_probe import probe_audio
    duration = probe_duration_seconds(path)
    window_s, overlap_s = float(window_s), max(0.0, min(float(overlap_s), float(window_s) / 4))
    if duration is not None and duration <= window_s:
        return run(str(path), str(dest), progress_callback or (lambda _p: None)) or str(dest)
    rate = int(probe_audio(str(path)).get('sample_rate') or 0)
    if not rate:
        raise ValueError(f"La fréquence du son est illisible : {os.path.basename(str(path))}")
    count = (max(1, math.ceil((duration - overlap_s) / (window_s - overlap_s))) if duration
             else None)
    if count:
        # Des fenêtres ÉGALES, au plus `window_s` : sans cela la dernière ne garde que le reste (2 s
        # sur 240 s pour une fenêtre de 120 s), et un moteur récurrent, reparti à froid, s'y écarte
        # du rendu d'un seul bloc (mesuré sur DeepFilterNet, revérification du 2026-12-16 : 2,7 dB
        # de rapport signal/écart sur ce bout, plus de 270 dB hors des jointures).
        window_s = (duration + (count - 1) * overlap_s) / count
    step = window_s - overlap_s
    full = int(round(window_s * rate))
    # Les fenêtres se lisent jusqu'à la FIN RÉELLE du son, pas jusqu'à sa durée sondée : une durée
    # illisible ou fausse (un MP3 à débit variable sans en-tête) ne fait passer ni le son entier d'un
    # bloc, ni une fenêtre vide au moteur (revérification du 2026-12-16). La durée sondée ne sert
    # qu'au découpage égal et à la progression.
    writer, tail, out_rate, index = None, None, 0, 0
    try:
        while True:
            audio, _ = decode_window(path, target_sr=rate, start_s=index * step,
                                     duration_s=window_s)
            if not len(audio):
                break
            piece_in = os.path.join(folder, f'window_{index}.wav')
            piece_out = os.path.join(folder, f'window_{index}_out.wav')
            sf.write(piece_in, audio, rate, subtype='FLOAT')
            share = count if count and index < count else index + 2

            def step_cb(percent, index=index, share=share):
                if progress_callback:
                    progress_callback(min(100, int((index * 100 + percent) / share)))
            run(piece_in, piece_out, step_cb)
            rendered, out_rate_here = sf.read(piece_out, dtype='float32', always_2d=True)
            rendered = rendered.mean(axis=1)
            if writer is None:
                out_rate = int(out_rate_here)
                # RF64 : au-delà de 4 Go (six heures en flottants à 48 kHz), un WAV ordinaire ne
                # tient plus — comme `split_channels`.
                writer = sf.SoundFile(str(dest), 'w', samplerate=out_rate, channels=1,
                                      subtype='FLOAT', format='RF64')
            elif int(out_rate_here) != out_rate:
                raise ValueError(f"Le moteur a rendu la fenêtre {index} à {out_rate_here} Hz, les "
                                 f"précédentes à {out_rate} Hz : le son ne se recompose pas.")
            # La durée de CETTE fenêtre à la fréquence rendue : un moteur arrondit à sa trame.
            expected = int(round(len(audio) / rate * out_rate))
            rendered = np.pad(rendered, (0, max(0, expected - len(rendered))))[:expected]
            fade = int(round(overlap_s * out_rate))
            if tail is not None and fade:
                n = min(fade, len(tail), len(rendered))
                ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
                rendered[:n] = tail[:n] * (1.0 - ramp) + rendered[:n] * ramp
            # La fenêtre a atteint la fin du son : plus courte qu'une fenêtre, ou pleine et rien
            # au-delà (deux échantillons au plus : l'arrondi de la position) — sans ce second cas,
            # une fenêtre finie pile sur la fin (des fenêtres égales le font toujours) en appelait
            # une de plus, faite du seul recouvrement.
            last = len(audio) < full or len(decode_window(
                path, target_sr=rate, start_s=index * step + window_s,
                duration_s=0.05)[0]) <= 2
            keep = rendered if last or not fade else rendered[:-fade]
            tail = None if last or not fade else rendered[-fade:]
            writer.write(keep)
            for leftover in (piece_in, piece_out):
                if os.path.exists(leftover):
                    os.remove(leftover)
            if last:
                break
            index += 1
    finally:
        if writer is not None:
            writer.close()
    if writer is None:
        raise ValueError(f"Le son ne se décode pas : {os.path.basename(str(path))}")
    return str(dest)


#: Les codecs SANS PERTE dont la profondeur se lit en bits (`probe_audio()['bits']`).
LOSSLESS_CODECS = frozenset({'flac', 'alac', 'wavpack', 'ape', 'tta', 'mlp', 'truehd'})


def pcm_codec_for(info: dict) -> str:
    """Le codec PCM d'un WAV qui garde la QUANTIFICATION du son sondé `info` (`probe_audio`) —
    2026-12-14, Fabien : « et qu'en est-il de la quantification du signal ? ».

    Un WAV, AIFF… garde son codec (`pcm_s24be` d'un AIFF → `pcm_s24le`, l'ordre d'octets du WAV) ;
    un son SANS PERTE (FLAC, ALAC…) sa profondeur (16, 24 ou 32 bits) ; la téléphonie compressée
    (A-law, µ-law, 8 bits non linéaires) et un son AVEC PERTE (MP3, AAC, Opus…), qui n'ont pas de
    profondeur, le 16 bits d'usage — le format de sortie les réencode ensuite."""
    codec = str((info or {}).get('codec') or '')
    if codec.startswith('pcm_') and codec not in ('pcm_alaw', 'pcm_mulaw'):
        if codec == 'pcm_s8':
            return 'pcm_u8'                       # le WAV ne range le 8 bits que non signé
        return codec[:-2] + 'le' if codec.endswith('be') else codec
    if codec in LOSSLESS_CODECS:
        bits = int((info or {}).get('bits') or 0)
        fmt = str((info or {}).get('sample_fmt') or '')
        if fmt.startswith('flt') and not bits:
            return 'pcm_f32le'
        return {24: 'pcm_s24le', 32: 'pcm_s32le'}.get(bits, 'pcm_s16le')
    return 'pcm_s16le'


@functools.lru_cache(maxsize=None)
def _has_soxr(ffmpeg: str) -> bool:
    """Le ffmpeg a-t-il le rééchantillonneur de haute précision (libsoxr) ?"""
    try:
        out = subprocess.run([ffmpeg, '-hide_banner', '-version'], capture_output=True, text=True,
                             timeout=20).stdout
    except Exception:
        return False
    return '--enable-libsoxr' in out


def merge_channels(paths, dest, *, rate: int = 0, codec: str = '') -> str:
    """Les sons MONO de `paths` (un par canal, dans l'ordre, même fréquence) recomposés en UN son
    de autant de canaux, écrit en WAV à `dest` — de fichier à fichier, rien en mémoire. L'inverse
    de `split_channels`.

    `rate` : la fréquence à rendre (0 = celle des sons reçus) ; `codec` : le codec PCM à rendre
    (`pcm_codec_for`, '' = celui du premier son s'il est PCM). C'est ce qui rend au son restauré
    la fréquence et la quantification de sa SOURCE (2026-12-14) : un rééchantillonnage soxr à
    haute précision ne change ni la hauteur ni la durée, et une réduction de profondeur se fait
    avec un dither triangulaire (l'usage, il évite la distorsion de quantification)."""
    import shutil

    from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe, adapt_path_for_ffmpeg
    from wama.common.utils.media_probe import probe_audio
    paths = [str(p) for p in paths]
    first = probe_audio(paths[0])
    own = str(first.get('codec') or '')
    codec = codec or (own if own.startswith('pcm_') else 'pcm_s16le')
    rate = int(rate or 0)
    if int(first.get('sample_rate') or 0) == rate:
        rate = 0
    same = [os.path.abspath(p) for p in paths] == [os.path.abspath(str(dest))]
    if len(paths) == 1 and not rate and codec == own:
        if not same:
            shutil.copyfile(paths[0], str(dest))
        return str(dest)
    if os.path.abspath(str(dest)) in {os.path.abspath(p) for p in paths}:
        # Sur place (un son mono déjà rendu à `dest`) : ffmpeg n'écrit pas sur ce qu'il lit.
        part = f'{os.path.splitext(str(dest))[0]}.part.wav'
        try:
            merge_channels(paths, part, rate=rate, codec=codec)
            os.replace(part, str(dest))
        finally:
            if os.path.exists(part):
                os.remove(part)
        return str(dest)
    _ff = get_ffmpeg_exe()
    options = [f'{rate}'] if rate else []
    if rate and _has_soxr(_ff):
        options += ['resampler=soxr', 'precision=28']
    if codec in ('pcm_s16le', 'pcm_u8'):
        options += ['dither_method=triangular']
    cmd = [_ff, '-nostdin', '-y', '-v', 'error']
    for p in paths:
        cmd += ['-i', adapt_path_for_ffmpeg(p, _ff)]
    graph = (''.join(f'[{i}:a:0]' for i in range(len(paths)))
             + (f'amerge=inputs={len(paths)}' if len(paths) > 1 else 'anull')
             + (',aresample=' + ':'.join(options) if options else '') + '[out]')
    cmd += ['-filter_complex', graph, '-map', '[out]', '-c:a', codec, '-rf64', 'auto',
            adapt_path_for_ffmpeg(str(dest), _ff)]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    return str(dest)


def kept_window_decoder(kept):
    """Un `decode(path, sr, start, duration)` — la forme de `decode_window`, que les sondes de
    parole acceptent injectée (`speech_activity`, `spoken_language`) — dont la fenêtre se lit sur
    l'axe de ce que la card GARDE (`kept`, sa coupe) : une sonde répartit alors ses fenêtres sur
    la seule durée gardée, et n'écoute jamais une plage masquée. Mono, comme `decode_window`."""
    from wama.common.utils.media_cut import source_ranges

    def decode(path, target_sr=16000, start_s=0.0, duration_s=None, mono=True):
        end = None if duration_s is None else float(start_s) + float(duration_s)
        pieces = source_ranges(kept, start_s, end)
        if not pieces:
            import numpy as np
            return np.zeros(0, dtype=np.float32), target_sr
        return decode_kept(path, target_sr, pieces, channels=1)[0], target_sr
    return decode


def decode_for_pyannote(path, target_sr: int = 16000):
    """
    Décode en dict `{'waveform': (channels, time) torch.Tensor, 'sample_rate': int}`
    attendu par les pipelines pyannote.audio — contourne le décodeur torchcodec interne.

    Raises:
        RuntimeError si le décodage échoue (l'appelant peut retomber sur le chemin brut).
    """
    import torch
    arr, sr = decode_audio(path, target_sr=target_sr, mono=False)
    waveform = torch.from_numpy(arr).float()
    if waveform.ndim == 1:
        waveform = waveform.unsqueeze(0)
    return {'waveform': waveform, 'sample_rate': sr}
