"""
Backend MuScriptor — un audio → un MIDI à une piste par instrument (tâche `audio-to-midi`).

MuScriptor (Kyutai + Mirelo, 2026, arXiv 2607.08168) : transformeur décodeur qui écrit les notes de
36 groupes d'instruments (voix et batterie comprises) par tranches de 5 s, puis cale le tout sur une
grille de temps trouvée par Beat This! (tempo, métrique, barres de mesure). Code MIT ; poids
CC BY-NC 4.0, dépôt HuggingFace à accès contrôlé (`PROSPECTION_PIPELINE`, veille du 2026-10-16).
Librairies par la route `library`, sans dépendances (`manifests/libraries/muscriptor.json`).

Ce que ce backend décide, et pourquoi :
  • il ne TÉLÉCHARGE RIEN : les fichiers du modèle sont DÉCLARÉS ici (`MUSCRIPTOR_FILES`, chacun
    avec son origine), lus par la découverte du catalogue et installés par le pilote `files` du
    model manager — comme MuseTalk. Deux viennent du Hub (dépôt à accès contrôlé : le jeton passe
    par l'installation), le point de contrôle de Beat This! du serveur de ses auteurs (source
    déclarée `beat_this`, pas de dépôt officiel sur le Hub). Désinstaller retire les trois.
    Laissées à elles-mêmes, les librairies rangeraient poids et point de contrôle dans le `$HOME`
    (`~/.cache/muscriptor`, `torch.hub`) : on leur passe les CHEMINS locaux ;
  • l'audio est décodé par la brique commune (`audio_decode`) : `beat_this` lit un fichier par
    `torchaudio.load`, cassé en WSL (`reference_torchcodec_broken`) — on lui passe le signal ;
  • DEUX PASSAGES (2026-10-22, #880 : « la partition complète ne ressort pas complète », Fabien) :
    laissé libre, le modèle manque l'essentiel de la VOIX d'un rendu YuE2 — mesuré sur #880, 61
    notes sur 4 fenêtres de 10 s (sur 22) ; à qui l'on DIT les instruments présents (`instruments=`
    de la librairie, une condition du modèle en plus d'un filtre), 436 notes sur 20 fenêtres, le
    reste inchangé (basse 286 → 292 notes, batterie 919 → 956). Un premier passage, rapide (par
    lots, sans le prologue forcé — `README` de la librairie), relève les instruments présents
    (`present_instruments`) ; le second transcrit en les nommant.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Optional

from .midi_extraction_base import MidiExtractionBackend

logger = logging.getLogger(__name__)

HF_REPO = "MuScriptor/muscriptor-large"
MODEL_KEY = f"huggingface:{HF_REPO}"
#: La fréquence que le modèle attend (`muscriptor.transcription_model._SAMPLE_RATE`).
SAMPLE_RATE = 16000

# Clé LITTÉRALE : l'inventaire la lit par AST. Nom, description et VRAM sont au REGISTRE.
SUPPORTED_MODELS = {
    "MuScriptor/muscriptor-large": {"model_key": "huggingface:MuScriptor/muscriptor-large"},
}

#: Le commit du dépôt du Hub dont les deux fichiers sont tirés (révision FIGÉE, pilote `files`).
HF_REVISION = "8809fdfbed2affa7ade94a7059e746e3880720e7"
WEIGHTS = 'model.safetensors'
BEAT_CHECKPOINT = 'beat_this/final0.ckpt'

#: Les fichiers du modèle, DÉCLARÉS (forme du pilote `files` : chemin sous le dossier du modèle,
#: taille et empreinte MESURÉES le 2026-10-16 sur les fichiers installés qui ont servi aux
#: transcriptions réussies, origine figée). `config.json` est lu par `load_model` à côté des
#: poids ; le point de contrôle de Beat This! (« final0 », celui de `detect_grid`) n'a pas de
#: dépôt sur le Hub — sa taille égale le `content-length` du serveur des auteurs.
MUSCRIPTOR_FILES = [
    {'path': WEIGHTS, 'size': 5465642136,
     'sha256': 'ac4eb6ea87dfc26b6ca6b954c6b967ab87ad4c7d08e078b25214f13ed051f397',
     'origin': {'source': 'huggingface', 'repo': HF_REPO, 'revision': HF_REVISION, 'file': WEIGHTS}},
    {'path': 'config.json', 'size': 125,
     'sha256': '16bedd02b18770e43740419b0d5777f231047e96e8987f498e8a1123c39c9852',
     'origin': {'source': 'huggingface', 'repo': HF_REPO, 'revision': HF_REVISION,
                'file': 'config.json'}},
    {'path': BEAT_CHECKPOINT, 'size': 81058141,
     'sha256': '8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331',
     'origin': {'source': 'beat_this', 'file': 'final0.ckpt'}},
]


def model_folder() -> Path:
    """Le dossier du modèle (`settings.MODEL_PATHS['music']['muscriptor']`), où le pilote
    `files` pose les fichiers déclarés."""
    from django.conf import settings
    return Path(settings.MODEL_PATHS['music']['muscriptor'])


def installed_file(relative: str) -> Path:
    """Un fichier déclaré, présent — sinon une erreur qui dit d'installer par le catalogue (ce
    backend ne télécharge rien)."""
    path = model_folder() / relative
    if not path.exists():
        raise RuntimeError(f"MuScriptor : {path} absent — installer « MuScriptor large » depuis le "
                           f"model manager (`pull_model {MODEL_KEY}`)")
    return path


#: Le passage de DÉTECTION des instruments : tranches de 5 s par lot (la valeur GPU de la
#: librairie hors prologue forcé), et ce qu'il faut pour tenir un instrument présent — au moins
#: `MIN_PRESENCE_CHUNKS` tranches ET `MIN_PRESENCE_SHARE` des tranches du morceau. Un instrument
#: NOMMÉ au second passage s'impose : une fausse piste vole les notes d'un vrai. Mesuré sur #880
#: (43 tranches, 2026-10-26) : des FLÛTES dans 2 tranches (5 %) et une guitare claire dans 3 (7 %)
#: passaient le seul plancher de 2 tranches — nommées, elles ont pris la voix des premières
#: mesures (relevé par Fabien) ; les vrais instruments sonnent dans 12 % (piano) à 72 % (basse,
#: batterie) des tranches.
DETECTION_BATCH = 4
MIN_PRESENCE_CHUNKS = 2
MIN_PRESENCE_SHARE = 0.10
#: Durée d'une tranche du modèle (`muscriptor.transcription_model._SEGMENT_DURATION`).
CHUNK_SECONDS = 5.0
#: Part de la progression donnée au passage de détection.
DETECTION_SHARE = 30


def present_instruments(events, known=None, min_chunks: int = MIN_PRESENCE_CHUNKS,
                        total_chunks: int = 0, min_share: float = MIN_PRESENCE_SHARE) -> list:
    """Les instruments qui sonnent dans au moins `min_chunks` tranches du flux d'événements de la
    librairie (`NoteStartEvent` : `instrument`, `start_time`) — et, si `total_chunks` est donné,
    dans au moins `min_share` d'entre elles —, triés ; `known`, s'il est donné, écarte un nom que
    la librairie ne saurait pas reprendre en condition (`program_<n>`)."""
    import math
    needed = max(min_chunks, math.ceil(min_share * total_chunks)) if total_chunks else min_chunks
    seen = {}
    for event in events:
        name = getattr(event, 'instrument', None)
        if name is None or not hasattr(event, 'start_time'):
            continue
        seen.setdefault(name, set()).add(int(event.start_time // CHUNK_SECONDS))
    return sorted(name for name, chunks in seen.items()
                  if len(chunks) >= needed and (known is None or name in known))


#: Tolérance (en temps) d'un temps à la phase dominante, et la part des temps qu'elle doit garder.
PHASE_TOLERANCE = 0.15
MIN_PHASE_SHARE = 0.6


def robust_tempo(beats):
    """(bpm, écart RMS en s, part des temps gardés, temps gardés) des temps `beats`, ajustés APRÈS
    re-numérotation de proche en proche (`audio_rhythm.beat_ranks`), sur leur PHASE DOMINANTE.

    POURQUOI (mesuré le 2026-10-16 sur cinq rendus YuE2) : `muscriptor.utils.beats.fit_tempo`
    ajuste le RANG de chaque temps contre son instant.
      • Un seul temps manqué (ou doublé) par le suivi décale tous les rangs suivants : #754 sortait
        à 181 ms d'écart autour de 88,5 bpm — re-numéroté, 21 ms (0,03 temps), tempo constant.
      • Un suivi qui bascule sur les CONTRETEMPS dans une section mêle des temps décalés d'un
        demi-temps : #755, #756, #343 restaient à ~0,28 temps d'écart — la signature d'un mélange de
        phases, pas d'un tempo qui dérive. On garde la phase majoritaire : retrait des temps à plus
        de `PHASE_TOLERANCE` temps, ajustement (deux tours).
      • La PREMIÈRE droite est robuste (Theil-Sen : pente médiane des paires, ordonnée médiane) :
        un ajustement aux moindres carrés penche vers un bloc de contretemps en fin de morceau,
        garde sa phase et rejette de bons temps (vu au test : 118,3 bpm pour 120)."""
    import numpy as np
    from wama.common.utils.audio_rhythm import beat_ranks
    beats = np.asarray(beats, dtype=float)
    # La numérotation COMMUNE des temps (2026-11-15) : de proche en proche. Celle d'ici divisait
    # l'écart au 1er temps par l'intervalle médian, qui dérive sur une grille arrondie à la trame
    # (28 ou 29 trames : médiane 29, intervalle réel 28,67 — trois rangs perdus sur 300 temps).
    ranks, times = beat_ranks(beats)
    total = len(times)
    first, second = np.triu_indices(len(times), 1)
    slope = float(np.median((times[second] - times[first]) / (ranks[second] - ranks[first])))
    intercept = float(np.median(times - slope * ranks))
    for _ in range(2):
        off = (times - (intercept + slope * ranks)) / slope
        inside = np.abs(off) <= PHASE_TOLERANCE
        if inside.sum() < 2:
            break
        ranks, times = ranks[inside], times[inside]
        slope, intercept = np.polyfit(ranks, times, 1)
    residual = times - (intercept + slope * ranks)
    return 60.0 / float(slope), float(residual.std()), len(times) / max(total, 1), times


def bar_phase(beats, downbeats, per_bar):
    """`(phase, rangs, instants)` : le rang dans la mesure (0 … `per_bar` − 1, compté sur les RANGS
    des temps suivis, `audio_rhythm.beat_ranks`) que la MAJORITÉ des temps forts suivis désigne ;
    None sans métrique ou sans temps fort. Un temps fort isolé qui tombe ailleurs (le premier d'une
    intro, mesuré le 2026-12-24) ne déplace plus les barres."""
    import numpy as np
    from wama.common.utils.audio_rhythm import beat_ranks
    ranks, times = beat_ranks(beats)
    downbeats = np.asarray(downbeats, dtype=float)
    if not per_bar or not len(downbeats) or not len(times):
        return None, ranks, times
    phases = [int(ranks[int(np.argmin(np.abs(times - d)))]) % per_bar for d in downbeats]
    return max(sorted(set(phases)), key=phases.count), ranks, times


def grid_anchor(beats, downbeats, bpm: float, per_bar) -> float:
    """L'instant (s) où la grille à tempo constant pose son premier temps fort : sur la DROITE de
    tous les temps suivis (au tempo `bpm` ; son ordonnée est la médiane de leurs écarts), à la
    phase de mesure de la majorité des temps forts (`bar_phase`).

    POURQUOI (mesuré le 2026-12-24 sur « Plus d'eau », card #1859) : la librairie pose la grille
    sur le PREMIER temps fort suivi (`detect_grid` : `downbeats[0]`), une seule valeur. Il tombait
    dans l'intro, un temps après la barre que les 82 autres désignent et 99 ms à côté de la droite :
    chaque barre de la partition complète tombait 90 ms APRÈS le temps joué (les temps suivis, eux,
    sont à 7 ms des attaques de la batterie), les notes s'écrivaient une double croche trop tôt et
    le métronome, qui bat ces barres, sonnait en retard. Sans métrique ni temps fort : le premier
    temps suivi, sur la droite."""
    import numpy as np
    phase, ranks, times = bar_phase(beats, downbeats, per_bar)
    step = 60.0 / bpm
    first = int(ranks[0])
    if phase is not None:
        first += (phase - first) % per_bar
    return float(np.median(times - step * ranks)) + step * first


def ranked_beats_per_bar(beats, downbeats):
    """Les temps par mesure comptés en RANGS entre deux temps forts suivis (la majorité) ; None
    sous trois temps forts. Pour un morceau dont le tempo dérive : la règle de la librairie
    (`infer_beats_per_bar`) divise des DURÉES par l'intervalle médian et n'y trouve aucun accord."""
    import numpy as np
    from wama.common.utils.audio_rhythm import beat_ranks
    ranks, times = beat_ranks(beats)
    downbeats = np.asarray(downbeats, dtype=float)
    if len(downbeats) < 3 or not len(times):
        return None
    at = [int(ranks[int(np.argmin(np.abs(times - d)))]) for d in downbeats]
    counts = [b - a for a, b in zip(at, at[1:]) if b - a >= 2]
    return max(sorted(set(counts)), key=counts.count) if counts else None


def first_bar_downbeat(beats, downbeats, per_bar):
    """Le premier temps fort SUIVI qui tombe sur la phase de la majorité (`bar_phase`) — ce qu'un
    morceau sans tempo constant donne à la notation pour sa mesure 1 (`midi_score.mark_downbeat`) ;
    le premier suivi quand la métrique est inconnue, None sans aucun."""
    import numpy as np
    downbeats = np.asarray(downbeats, dtype=float)
    if not len(downbeats):
        return None
    per_bar = per_bar or ranked_beats_per_bar(beats, downbeats)
    phase, ranks, times = bar_phase(beats, downbeats, per_bar)
    for moment in downbeats:
        if phase is None or int(ranks[int(np.argmin(np.abs(times - moment)))]) % per_bar == phase:
            return float(moment)
    return float(downbeats[0])


def beat_grid(wav, rate: int, checkpoint: str, device: str):
    """La grille de temps de MuScriptor (`BeatGrid`) : UN suivi (Beat This!, le point de contrôle
    de la librairie), jugé par SA règle (`fit_tempo` et `MAX_TEMPO_RESIDUAL`, celles de son
    `detect_grid`), puis, si elle refuse un tempo « non fixe », le même suivi re-numéroté
    (`robust_tempo`), jugé au MÊME seuil. Lève `BeatDetectionError` si les deux refusent — le
    morceau n'a alors vraiment pas de tempo fixe.

    Le suivi est fait ICI et non par `detect_grid` (2026-12-24) : elle ne rend que le premier
    temps fort, et c'est sur lui qu'elle ancre la grille — `grid_anchor` a besoin de tous."""
    import numpy as np
    from beat_this.inference import Audio2Beats
    from muscriptor.utils.beats import (MAX_TEMPO_RESIDUAL, MIN_BEATS, BeatDetectionError,
                                        BeatGrid, fit_tempo, infer_beats_per_bar)
    if wav.shape[-1] < rate:                         # la borne de la librairie : une seconde
        raise BeatDetectionError(f"Audio de {wav.shape[-1] / rate:.2f} s : trop court pour un tempo")
    signal = wav.mean(dim=0).detach().cpu().numpy()
    beats, downbeats = Audio2Beats(checkpoint_path=checkpoint, device=device, dbn=False)(signal, rate)
    beats, downbeats = np.asarray(beats, dtype=float), np.asarray(downbeats, dtype=float)
    if len(beats) < MIN_BEATS:
        raise BeatDetectionError(f"{len(beats)} temps suivis, il en faut {MIN_BEATS}")
    bpm, residual = fit_tempo(beats)
    kept = beats
    if residual > MAX_TEMPO_RESIDUAL * 60.0 / bpm:
        refused = BeatDetectionError(
            f"The recording has no fixed tempo (beats deviate {residual * 1000:.0f} ms RMS from a "
            f"constant {bpm:.1f} BPM)")
        # Le premier TEMPS FORT (2026-10-26, relevé par Fabien sur #880 : la partition complète
        # commençait sur le 1er temps, l'anacrouse perdue) : même refusé, le suivi dit où tombe la
        # mesure 1 — le refus le porte, `extract_midi` l'écrit dans le MIDI (`midi_score.mark_downbeat`).
        refused.first_downbeat = first_bar_downbeat(beats, downbeats, infer_beats_per_bar(beats, downbeats))
        bpm, residual, share, kept = robust_tempo(beats)
        if residual > MAX_TEMPO_RESIDUAL * 60.0 / bpm or share < MIN_PHASE_SHARE:
            raise refused
        logger.info("[MuScriptor] grille re-numérotée : %.2f bpm (écart %.0f ms, %.0f %% des temps ; %s)",
                    bpm, residual * 1000, share * 100, refused)
    # Les temps de la PHASE GARDÉE : la librairie y mesure le retard des attaques
    # (`BeatGrid.with_onset_delay`) — des contretemps le fausseraient d'un demi-temps.
    per_bar = infer_beats_per_bar(kept, downbeats)
    anchor = grid_anchor(kept, downbeats, bpm, per_bar)
    logger.info("[MuScriptor] grille : %.3f bpm, %s, premier temps fort à %.3f s (suivi : %s)",
                bpm, f"{per_bar}/4" if per_bar else "métrique inconnue", anchor,
                f"{downbeats[0]:.3f} s" if len(downbeats) else "aucun")
    return BeatGrid(bpm=bpm, beats_per_bar=per_bar, first_downbeat=anchor, beats=kept)


class MuScriptorBackend(MidiExtractionBackend):
    """MuScriptor : un audio de morceau → son MIDI multi-instrument."""

    ENGINE = "muscriptor"
    name = "muscriptor"
    display_name = "MuScriptor"
    recommended_vram_gb = 8.0
    description = "Audio → MIDI multi-instrument (MuScriptor large, Kyutai + Mirelo)."
    REQUIRED_PACKAGES = ["muscriptor", "beat_this", "rotary_embedding_torch"]
    # Noms pip (≠ noms d'import) ; sans dépendances, comme leurs manifestes de librairie
    # (`constraints.no_deps`) : les dépendances PyPI de muscriptor déplaceraient starlette.
    PIP_PACKAGES = ["muscriptor", "beat-this", "rotary-embedding-torch"]
    PIP_NO_DEPS = True

    def __init__(self):
        super().__init__()
        self._model = None

    def load(self, model: Optional[str] = None) -> bool:
        if self._model is not None:
            return True
        import torch
        from muscriptor.transcription_model import TranscriptionModel

        weights = installed_file(WEIGHTS)
        installed_file('config.json')
        device = "cuda" if torch.cuda.is_available() else "cpu"
        # float32 + autocast fp16 sur CUDA : le choix par défaut de la librairie hors MPS.
        self._model = TranscriptionModel.load_model(weights_path=weights, device=device)
        self._loaded = True
        self._current_model = HF_REPO
        logger.info("[MuScriptor] chargé (%s, %s)", HF_REVISION[:12], device)
        return True

    def unload(self) -> None:
        if self._model is None:
            return
        self._model = None
        self._loaded = False
        self._current_model = None
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass
        logger.info("[MuScriptor] déchargé")

    def extract_midi(
        self,
        model_id: str,
        audio_path: str,
        output_dir: Optional[str] = None,
        progress_callback: Optional[Callable[[int], None]] = None,
        kept=None,
        pulse_path: Optional[str] = None,
        pulse_kept=None,
    ) -> bytes:
        if self._model is None:
            self.load()
        import torch
        from muscriptor.events import ProgressEvent
        from muscriptor.utils.beats import BeatDetectionError
        from wama.common.utils.audio_decode import decode_used

        if progress_callback:
            progress_callback(0)
        # `kept` : la coupe de la card en pointages — ses plages seules, décodées en mémoire.
        samples, rate = decode_used(audio_path, SAMPLE_RATE, kept)
        wav = torch.from_numpy(samples).float().unsqueeze(0)          # [1, T], mono 16 kHz
        # `pulse_path` : la grille de temps se lit sur le MORCEAU dont cet audio est une piste (même
        # axe) — sur #1632 (2026-12-24), les quatre pistes posaient leur mesure 1 à 0,42 s quand le
        # morceau la pose à 0,31 s une mesure plus loin : la numérotation des mesures différait.
        timed = wav
        if pulse_path:
            pulse, _rate = decode_used(pulse_path, SAMPLE_RATE, pulse_kept)
            timed = torch.from_numpy(pulse).float().unsqueeze(0)
        downbeat = None
        try:
            grid = beat_grid(timed, rate, str(installed_file(BEAT_CHECKPOINT)), str(self._model._device))
        except BeatDetectionError as error:
            # Un morceau sans tempo stable s'écrit au tempo de remplacement, sans métrique —
            # la règle « best-effort » de la librairie, dite au journal. Le premier temps fort
            # que le suivi a quand même trouvé suit (`first_downbeat`) : la notation y cale la
            # mesure 1, l'anacrouse avant (2026-10-26).
            logger.warning("[MuScriptor] pas de grille de temps (%s) : tempo de remplacement", error)
            grid = None
            downbeat = getattr(error, 'first_downbeat', None)

        from muscriptor.tokenizer.mt3 import MT3_FULL_PLUS_GROUP_NAMES

        def events(start, end, **options):
            for ev in self._model.transcribe((wav, rate), **options):
                if isinstance(ev, ProgressEvent) and progress_callback and ev.total:
                    progress_callback(start + int((end - start) * ev.completed / ev.total))
                yield ev

        with torch.inference_mode():
            # 1er passage, rapide : quels instruments sonnent ? 2ᵉ : la transcription, en les nommant.
            import math
            present = present_instruments(
                events(0, DETECTION_SHARE, prelude_forcing=False, batch_size=DETECTION_BATCH),
                known=MT3_FULL_PLUS_GROUP_NAMES,
                total_chunks=math.ceil(samples.shape[-1] / rate / CHUNK_SECONDS))
            logger.info("[MuScriptor] instruments présents : %s", ', '.join(present) or 'aucun')
            midi = self._model.events_to_midi_bytes(
                events(DETECTION_SHARE, 95, instruments=present or None), beat_grid=grid)
        if not midi:
            raise RuntimeError("MuScriptor n'a rien transcrit")
        if downbeat is not None:
            from wama.common.utils.midi_score import mark_downbeat
            midi = mark_downbeat(midi, downbeat)
        if progress_callback:
            progress_callback(100)
        return midi
