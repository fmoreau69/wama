"""RECOMPOSER un morceau depuis ses pistes séparées (2026-11-16, demande de Fabien : « refusionner les
stems pour recréer un audio complet ou partiel — par exemple en retirant seulement la batterie »).

Fabien le craignait : séparer puis fusionner DÉGRADE le son — chaque piste porte les défauts de la
séparation. La règle d'ici ne fusionne donc pas les pistes gardées : elle part de l'ORIGINAL et lui
RETIRE ce qu'on baisse,

        mélange = original + Σ (gain − 1) · piste

— tout à 1, c'est l'original exact, sans aucune perte ; une piste à 0 est retranchée, et seuls les
défauts de CETTE piste touchent le reste. La même formule servira le mixage en temps réel (gains
continus, dans la page).

Une piste AJOUTÉE (2026-12-31, accord de Fabien) n'est pas dans l'original : elle s'y ADDITIONNE, à son niveau et à son
départ,

        mélange = original + Σ (gain − 1) · piste séparée + Σ gain · piste ajoutée

— le résultat s'allonge jusqu'à son dernier son quand elle dépasse la fin du morceau. Sans piste ajoutée, rien ne change.

Les pistes d'une séparation sont calées à l'échantillon sur leur original : lues à la même
fréquence (`audio_decode.decode_stereo`), elles se superposent sans décalage. Un mélange qui
dépasserait la pleine échelle est ramené dessous (jamais écrêté).

    mix(original, stems, gains, rate, kept, added, open_end) -> ((2, n) float32, rate)
    write_wav(path, samples, rate)
"""
from __future__ import annotations


def laid(out, part, start: float, rate: int, kept=None, open_end: bool = True):
    """`out` avec `part` ajoutée à partir de `start` (secondes de l'ORIGINAL ; négatif : son début ne s'entend pas). `kept` :
    les seules plages de l'original que `out` tient, bout à bout — la piste ne s'y entend que là où elles tombent.
    `open_end` : `out` va jusqu'à la fin de l'original, la piste peut la dépasser."""
    import numpy as np
    first, at = round(start * rate), 0
    windows = [(round(a * rate), round(b * rate)) for a, b in kept] if kept else [(0, out.shape[1])]
    for index, (low, high) in enumerate(windows):
        end = first + part.shape[1]
        begin, end = max(low, first), end if open_end and index == len(windows) - 1 else min(high, end)
        if end > begin:
            place = at + begin - low
            if place + end - begin > out.shape[1]:
                out = np.pad(out, ((0, 0), (0, place + end - begin - out.shape[1])))
            out[:, place:place + end - begin] += part[:, begin - first:end - first]
        at += high - low
    return out


def mix(original: str, stems: dict, gains: dict, rate: int = 44100, kept=None, added=(), open_end: bool = True):
    """L'original (chemin) recomposé : chaque piste `stems[clé]` (chemin) pondérée par `gains[clé]`
    (1 = telle quelle, 0 = retirée ; une clé sans gain reste à 1). `kept` : la coupe de la card en
    POINTAGES sur l'original (`TaskContext.kept_ranges`) — ses pistes ont été séparées de ces seules
    plages, bout à bout : l'original en est lu de même, en mémoire (`decode_kept`, deux canaux).
    `added` : les pistes ajoutées, `[{'path', 'gain', 'start', 'kept'}]` (`laid`, sa propre coupe d'abord)."""
    import numpy as np
    from .audio_decode import decode_kept, decode_stereo
    if kept:
        base = decode_kept(original, rate, kept, channels=2)
    else:
        base, rate = decode_stereo(original, rate)
    out = base.copy()
    for key, gain in (gains or {}).items():
        path = (stems or {}).get(key)
        if not path or float(gain) == 1.0:
            continue
        part, _ = decode_stereo(path, rate)
        n = min(out.shape[1], part.shape[1])
        out[:, :n] += (float(gain) - 1.0) * part[:, :n]
    for one in added or ():
        if not float(one['gain']):
            continue
        part = (decode_kept(one['path'], rate, one['kept'], channels=2) if one.get('kept')
                else decode_stereo(one['path'], rate)[0])
        out = laid(out, float(one['gain']) * part, float(one.get('start') or 0), rate, kept, open_end)
    peak = float(np.abs(out).max()) if out.size else 0.0
    if peak > 1.0:
        out /= peak
    return out, rate


def write_wav(path, samples, rate: int) -> None:
    import soundfile as sf
    sf.write(str(path), samples.T, rate, subtype='PCM_16')
