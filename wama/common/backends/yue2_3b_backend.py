"""
Backend YuE2‑3B – moteur « yue ».

Les poids du modèle sont déjà installés ; on les récupère via
`component_paths('huggingface:m-a-p/YuE2-3B')` (rôle « model ») et le VAE via
`component_repos('huggingface:m-a-p/YuE2-3B')` (rôle « vae »).  
Le moteur est fourni sous forme de paquet vendorisé : le code se trouve dans
`settings.BACKEND_VENDOR_DIR/yue/` et s’importe avec
`self.import_vendored('<paquet>.<module>', subdir='src')`.  
Le backend charge une instance de `YuE2Pipeline` (vendored) et l’utilise pour
générer le fichier audio demandé. Le moteur ne supporte pas le paramètre
`melody_path` ; il ne contrôle pas directement la durée, on le signale dans le
log. La VRAM du processus est libérée à `unload()` via
`torch.cuda.set_per_process_memory_fraction(1.0)`.
"""

import logging
import os
import re
from pathlib import Path
from typing import Callable, Optional

from .music_generation_base import MusicGenerationBackend, split_caption_lyrics

logger = logging.getLogger(__name__)

#: Un symbole d'ACCORD dans le corps d'un ABC : `"C"`, `"Am7"`, `"F#m/C#"` — la forme que rendent
#: SheetSage2 et la planification de YuE2 (mesuré le 2026-10-03). Les lignes d'en-tête sont
#: écartées avant : `V: … name="Vocal Melody"` porte aussi des guillemets.
_ABC_CHORD = re.compile(r'"[A-G][#b]?[^"]*"')
_ABC_HEADER = re.compile(r'^\s*(?:[A-Za-z]:|%)')


def cot_for_score(abc: str) -> str:
    """Le mode de YuE2 que la partition DIT : `melody` pour une mélodie sans accords — la chaîne
    du COVER que prescrit la doc du moteur (SheetSage2 `melody_only` → `cot="melody"`) —, `full`
    dès qu'un accord est écrit (partition éditée, partition planifiée)."""
    body = (line for line in (abc or '').splitlines() if not _ABC_HEADER.match(line))
    return 'full' if any(_ABC_CHORD.search(line) for line in body) else 'melody'


def melody_only_abc(abc: str) -> str:
    """La partition SANS ses accords — ce que SheetSage2 rend en `melody_only=True`, que la chaîne
    du cover donne à jouer (`cot="melody"`). Le composer extrait désormais la partition COMPLÈTE,
    pour la montrer et l'éditer accords compris, et n'en passe que celle-ci au rendu (décision de
    Fabien, 2026-10-16). Les lignes d'en-tête sont laissées telles quelles, comme pour
    `cot_for_score` : même définition d'un accord, un seul lieu."""
    return '\n'.join(line if _ABC_HEADER.match(line) else _ABC_CHORD.sub('', line)
                     for line in (abc or '').split('\n'))


#: Les deux voix que YuE2 SUIT — le format de toutes les partitions de son moteur
#: (`vendor/yue/examples/*.abc` : « Vocal Melody » et « Ins Melody », plus les accords).
YUE_VOICES = ('Vocal', 'Ins')
_ABC_VOICE = re.compile(r'^\s*V:\s*([^\s\]]+)(.*)$')
#: Une partie CHANTÉE, reconnue à son identifiant ou à son nom (`name="Voix"` de la notation
#: commune, `voice` de MuScriptor, `Vocal` de SheetSage2).
_SUNG = re.compile(r'(?i)voi(x|ce)|vocal|chant|sing|lead')
_VOCAL_HEADER = 'V: Vocal clef=treble name="Vocal Melody" snm="Vocal"'


def lead_sheet_abc(abc: str) -> str:
    """Une partition ABC ramenée à ce que YuE2 sait SUIVRE (2026-10-26, décision de Fabien : une
    partition COMPLÈTE fournie). YuE2 attend `Vocal`, `Ins` et des accords ; une partition à N
    parties nommées par instrument (la partition complète du composer) ne correspond pas : on en
    garde la partie CHANTÉE, renommée `Vocal` — la mélodie que le rendu suit, comme un cover
    (`cot="melody"`). Sans partie chantée, la première partie qui n'est pas une batterie. Une
    partition déjà au format de YuE2, ou sans voix déclarée, est rendue telle quelle."""
    lines = (abc or '').split('\n')
    voices = {}                                  # id → (nom, définition) dans l'ordre
    for line in lines:
        found = _ABC_VOICE.match(line)
        if found and ('name=' in found.group(2) or 'clef=' in found.group(2)):
            voices.setdefault(found.group(1), found.group(2))
    if not voices or set(voices) <= set(YUE_VOICES):
        return abc
    chosen = next((vid for vid, rest in voices.items() if _SUNG.search(vid + rest)), None)
    if chosen is None:
        chosen = next((vid for vid, rest in voices.items() if 'clef=perc' not in rest), None)
    if chosen is None:
        return abc
    out, current = [], None
    for line in lines:
        found = _ABC_VOICE.match(line)
        if found:
            vid, rest = found.group(1), found.group(2)
            if 'name=' in rest or 'clef=' in rest:          # une DÉFINITION de voix (en-tête)
                if vid == chosen:
                    out.append(_VOCAL_HEADER)
                continue
            current = vid                                     # le corps passe à cette voix
            if vid == chosen:
                out.append('V: Vocal')
            continue
        if current is None:
            # L'en-tête : l'ordre des portées et la carte de percussion parlent des voix retirées.
            if not line.startswith(('%%score', '%%staves', '%%percmap')):
                out.append(line)
        elif current == chosen:
            out.append(line)
    return '\n'.join(out)

# ----------------------------------------------------------------------
# Inventaire des modèles supportés (module‑level)
# ----------------------------------------------------------------------
# Le nom de sa ligne de catalogue, et RIEN d'autre : nom, description et VRAM sont au
# REGISTRE (l'inventaire ne lit que la clé) — 2026-10-06, `backend_proposals`.
SUPPORTED_MODELS = {
    "m-a-p/YuE2-3B": {"model_key": "huggingface:m-a-p/YuE2-3B"},
}


class YuE2Backend(MusicGenerationBackend):
    """Backend pour le modèle YuE2‑3B (moteur « yue »)."""

    # ── métadonnées requises par le contrat commun ───────────────────────
    ENGINE = "yue"
    # `mido` (2026-10-01, route library) : lecture des partitions MIDI (`_midi_events`, par la
    # lecture commune `midi_score.read_midi`).
    REQUIRED_PACKAGES = ["torch", "soundfile", "mido"]
    name = "YuE2-3B"
    display_name = "YuE2‑3B – Text‑to‑Music"
    recommended_vram_gb = 8.8
    description = "YuE2‑3B – génération musicale à partir de texte, via le moteur yue."
    VENDORED = True
    #: La chaîne du moteur est déjà en deux temps (`YuE2Pipeline.plan()` → partition, puis le
    #: rendu qui la suit) : la card du composer les montre comme deux process (`plan_score`).
    supports_score_planning = True
    #: Graine fixe tant que le composer n'en fournit pas — la MÊME pour la partition et le rendu.
    SEED = 0
    #: YuE tire, mais ce moteur WAMA ne transmet pas de température au pipeline : dit tel quel, le
    #: réglage se grise plutôt que d'être ignoré en silence (2026-10-21).
    default_temperature = None
    #: …et il tire avec une GRAINE FIXE (`SEED`) : même prompt, même morceau — dit sous le réglage.
    reproducible = True
    #: La graine de la card remplace `SEED` (2026-10-22) — une autre version du même morceau, la
    #: MÊME pour la partition et le rendu. Pas de top_p transmis au pipeline.
    reads_seed = True
    default_top_p = None
    #: Et il ne lit PAS la durée (2026-12-06) : la chanson dure ce que ses paroles et sa partition
    #: font durer (`generate` la consigne seulement au journal). Le curseur « Durée » se grise.
    supports_duration = False

    # ------------------------------------------------------------------
    # Gestion du cycle de vie
    # ------------------------------------------------------------------
    def __init__(self):
        self._pipeline = None
        self._warm = False

    @property
    def is_loaded(self) -> bool:
        return self._warm

    def load(self, model: Optional[str] = None) -> bool:
        """
        Initialise le pipeline YuE2.

        Le paramètre *model* n’est pas utilisé ; le backend charge toujours le
        modèle déclaré dans le catalogue « huggingface:m-a-p/YuE2-3B ».
        """
        # Import du code vendorisé
        pipeline_mod = self.import_vendored("yue2.pipeline", subdir="src")
        YuE2Pipeline = getattr(pipeline_mod, "YuE2Pipeline")

        # Chemins des poids du modèle principal
        from wama.common.utils.model_components import component_paths, component_repos

        model_paths = component_paths("huggingface:m-a-p/YuE2-3B")
        if "model" not in model_paths:
            raise RuntimeError("Composant « model » introuvable pour YuE2‑3B")
        model_dir = model_paths["model"].parent

        # Chemins du VAE (déclaré comme dépôt séparé)
        repos = component_repos("huggingface:m-a-p/YuE2-3B")
        vae_info = repos.get("vae")
        if not vae_info:
            raise RuntimeError("Composant « vae » introuvable pour YuE2‑3B")
        vae_repo, vae_cache = vae_info

        # Instanciation du pipeline – on désactive le progress bar interne
        self._pipeline = YuE2Pipeline.from_pretrained(
            model=model_dir,
            vae=vae_repo,
            cache_dir=str(vae_cache),
            progress=False,
        )
        self._warm = True
        return True

    def unload(self) -> None:
        """Libère le pipeline et réinitialise la limite de VRAM du processus.

        Le pipeline vendorisé se FERME (`close()` : il lâche ses modèles et son décodeur) avant
        d'être oublié — l'oublier seul laissait ses poids au ramasse-miettes (2026-10-02)."""
        pipeline, self._pipeline = self._pipeline, None
        self._warm = False
        if pipeline is not None:
            try:
                pipeline.close()
            except Exception:
                logger.warning("[YuE2Backend] fermeture du pipeline incomplète", exc_info=True)
            del pipeline
        import gc
        gc.collect()
        try:
            import torch

            if torch.cuda.is_available():
                # Le pipeline vendorisé pose SON plafond au process à sa construction (budget
                # mémoire − 2 Gio). On rend au process le plafond du GOUVERNEUR, pas 1.0 : sans
                # lui, une allocation qui dépasse la carte déborde en RAM hôte sous WSL2 au lieu
                # d'échouer (`resource_governor.configure_cuda_process`).
                from wama.common.services.resource_governor import ALLOCATOR_CAP_FRACTION
                torch.cuda.set_per_process_memory_fraction(ALLOCATOR_CAP_FRACTION)
                torch.cuda.empty_cache()
        except Exception:
            pass

    #: Le compilateur de partition DU MOTEUR (vendorisé, importé tel quel — jamais recopié) :
    #: notes → ABC dans le dialecte instrumental de YuE2 (mélodie en voix `Ins`).
    SCORE_COMPILER_DIR = "skills/yue2-music/instrumental/scripts"
    #: Grille de quantification : 1/8 de noire (= L:1/32), la grille binaire du compilateur.
    MIDI_GRID = 8
    #: Le lecteur de partition DU MOTEUR (vendorisé, importé tel quel) : le dialecte à deux voix de
    #: YuE2 et SheetSage2, temps exacts, refus de ce qu'il ne connaît pas.
    SCORE_READER_DIR = "skills/yue2-music/scripts"

    @classmethod
    def score_sections(cls, abc: str) -> list:
        """Les SECTIONS d'une partition native (`% verse`, `% chorus`… — `references/abc-editing.md`) :
        `[{name, start, end, sings}]`, en secondes au tempo écrit ; `sings` : la voix `Vocal` y porte
        une note. Le lecteur du moteur donne les mesures et les notes ; seule la correspondance
        entre un commentaire et ses mesures s'établit ici. Lève `ValueError` hors du dialecte."""
        from wama.common.utils.score_timing import without_sync
        reader = cls.import_vendored("abc_tools", subdir=cls.SCORE_READER_DIR)
        # Ses REPÈRES retirés (`score_timing`) : une ligne `% wama-sync:` serait lue comme un nom.
        score = reader.parse_abc(without_sync(abc))
        vocal = score.voices["Vocal"]
        seconds = lambda quarters: float(quarters * 60 / score.bpm)    # noqa: E731
        sections, name, opens, bar = [], '', True, 0
        for index, line in enumerate(score.text.splitlines()):
            if line.startswith("% "):
                name, opens = line[2:].strip(), True
                continue
            if score.music_lines.get(index) != "Vocal":
                continue
            count = sum(int(cell.strip()[1:] or 1) if re.fullmatch(r"Z[2-4]?", cell.strip()) else 1
                        for cell in line[:-1].split("|"))
            first, last = vocal.bars[bar], vocal.bars[bar + count - 1]
            start, end = first[0], last[0] + last[1]
            if opens or not sections:
                sections.append({'name': name or 'verse', 'start': start, 'end': end})
                opens = False
            sections[-1]['end'] = end
            bar += count
        return [{'name': s['name'], 'start': seconds(s['start']), 'end': seconds(s['end']),
                 'sings': any(s['start'] <= note[0] < s['end'] for note in vocal.notes)}
                for s in sections]

    @classmethod
    def _score_abc(cls, score_path: str) -> str:
        """Le texte ABC d'une partition — ou un refus qui DIT pourquoi.

        - `.abc` : donné tel quel ;
        - `.mid`/`.midi` (2026-10-01) : lu par la lecture MIDI commune (`midi_score.read_midi`,
          `mido` par la route `library`), réduit à UNE ligne
          mélodique (`_midi_events`), puis compilé par le compilateur du moteur — un
          convertisseur générique produirait un ABC hors des conventions de YuE2 ;
        - MusicXML (`.musicxml`, `.mxl`, 2026-11-06) : mis en ABC par la brique commune
          (`musicxml_score`, xml2abc) — il était refusé faute de conversion — puis traité comme un
          ABC importé (ramené à sa partie chantée)."""
        suffix = Path(score_path).suffix.lower()
        if suffix in (".musicxml", ".mxl"):
            from wama.common.utils.musicxml_score import musicxml_to_abc, read_musicxml
            try:
                return lead_sheet_abc(musicxml_to_abc(read_musicxml(score_path)))
            except (ValueError, KeyError, OSError) as exc:
                raise ValueError(f"Partition MusicXML non convertible pour YuE2 : {exc}") from exc
        if suffix in (".mid", ".midi"):
            compiler = cls.import_vendored("compile_score", subdir=cls.SCORE_COMPILER_DIR)
            try:
                text, _check = compiler.compile_events(cls._midi_events(score_path))
            except (ValueError, KeyError, TypeError) as exc:
                raise ValueError(f"Partition MIDI non convertible pour YuE2 : {exc}") from exc
            return text
        if suffix != ".abc":
            raise ValueError(
                f"YuE2‑3B suit une partition ABC, MIDI ou MusicXML ; la conversion "
                f"{suffix or 'de ce fichier'} → ABC n'est pas disponible.")
        from wama.common.utils.score_timing import without_sync
        # Les REPÈRES de la partition (`score_timing`, 2026-11-15) sont à WAMA, pas au moteur.
        text = without_sync(Path(score_path).read_text(encoding="utf-8", errors="replace")).strip()
        if not text:
            raise ValueError("La partition ABC fournie est vide.")
        # Une partition COMPLÈTE (une partie par instrument) n'est pas au format que YuE2 suit :
        # ramenée à sa partie chantée (`lead_sheet_abc`, 2026-10-26).
        return lead_sheet_abc(text)

    @classmethod
    def _midi_events(cls, midi_path: str) -> dict:
        """Un fichier MIDI → les ÉVÉNEMENTS du compilateur du moteur (`event-schema.md`) :
        `{bpm, key, bars, notes}`, temps en noires (fractions sur la grille `MIDI_GRID`).

        Le compilateur n'accepte qu'UNE ligne mélodique : la polyphonie est réduite à la note la
        plus HAUTE de chaque attaque (ligne de dessus), chaque note s'arrête à l'attaque suivante,
        et la batterie (canal 10) est écartée. Tempo, mesure et tonalité : les premiers que le
        fichier déclare, sinon 120, 4/4, Do. Le fichier se lit par la LECTURE MIDI commune
        (`common/utils/midi_score.read_midi`), extraite au second consommateur le 2026-10-16 (la
        notation de la partition complète du composer)."""
        import math
        from fractions import Fraction

        from wama.common.utils.midi_score import read_midi

        song = read_midi(midi_path)
        tpb = song.ticks_per_beat
        tempo = song.tempi[0][1] if song.tempi else None
        meter, key = song.meter, song.key
        # La partie CHANTÉE quand le fichier en nomme une (2026-10-26 : une partition complète, une
        # partie par instrument — la ligne du dessus mêlerait la voix et les instruments) ; sinon
        # toutes les parties mélodiques, dont on garde la ligne du dessus.
        pitched = [part for part in song.parts if not part.is_drum]
        sung = [part for part in pitched if _SUNG.search(part.name or '')]
        notes = [note for part in (sung or pitched) for note in part.notes]
        if not notes:
            raise ValueError("aucune note jouée dans le fichier MIDI (batterie exceptée)")

        def q(ticks):
            return Fraction(round(ticks * cls.MIDI_GRID / tpb), cls.MIDI_GRID)

        lead = {}
        for start, end, pitch in notes:
            s, e = q(start), q(end)
            e = max(e, s + Fraction(1, cls.MIDI_GRID))
            if s not in lead or pitch > lead[s][1]:
                lead[s] = (e, pitch)
        onsets = sorted(lead)
        events = []
        for i, s in enumerate(onsets):
            e, pitch = lead[s]
            if i + 1 < len(onsets):
                e = min(e, onsets[i + 1])
            events.append([str(s), str(e - s), int(pitch)])
        num, den = meter or (4, 4)
        bar = Fraction(4 * num, den)
        end = max(Fraction(ev[0]) + Fraction(ev[1]) for ev in events)
        n_bars = max(1, math.ceil(end / bar))
        try:
            compiler = cls.import_vendored("compile_score", subdir=cls.SCORE_COMPILER_DIR)
            compiler.key_accidentals(key or "C")
        except Exception:
            key = None                                   # tonalité illisible : Do, sans deviner
        return {
            "bpm": max(1, round(60_000_000 / tempo)) if tempo else 120,
            "key": key or "C",
            "bars": [{"meter": f"{num}/{den}"}] + [{} for _ in range(n_bars - 1)],
            "notes": events,
        }

    @classmethod
    def instrumental_abc(cls, abc: str) -> str:
        """La partition que YuE2 joue SANS CHANTER (2026-12-20, card #3199 : « J'ai demandé une
        instrumentale, mais il y a du chant ») : la mélodie de la voix `Vocal` passe dans la voix
        `Ins`, `Vocal` ne garde que silences et accords — la conversion DU MOTEUR
        (`instrumentalize.convert_score`, vendorisée, importée telle quelle), que sa recette
        prescrit pour toute musique instrumentale, cover compris (`skills/yue2-music/instrumental/
        SKILL.md` : « 将 Vocal 旋律移到 Ins 后重新生成音频 » ; `README.md` : « the skill moves the
        vocal melody into the instrumental part before rendering »). Sans paroles, une voix `Vocal`
        qui porte des notes est CHANTÉE quand même — mesuré : 157 notes vocalisées sur #3199.

        Les libellés de section que le moteur ne connaît pas (`% silence` de SheetSage2) sont
        retirés avant : sa conversion les refuse, et ils ne portent aucune note. Lève `ValueError`
        quand la partition ne se convertit pas — jamais un rendu chanté à la place."""
        mover = cls.import_vendored("instrumentalize", subdir=cls.SCORE_COMPILER_DIR)
        known = cls.import_vendored("compile_score", subdir=cls.SCORE_COMPILER_DIR).SECTIONS
        kept = [line for line in (abc or "").split("\n")
                if not (line.startswith("% ") and line[2:].strip() not in known)]
        try:
            converted, check = mover.convert_score("\n".join(kept))
        except (ValueError, KeyError, TypeError) as exc:
            raise ValueError(f"Partition non jouable sans voix par YuE2 : {exc}") from exc
        logger.info("[YuE2Backend] instrumental : %s notes de « Vocal » passées dans « Ins » "
                    "(%s notes d'« Ins » raccourcies)", check["vocal_notes_before"],
                    len(check["affected_ins_notes"]))
        return converted

    @staticmethod
    def instrumental_style(style: str) -> str:
        """Le style d'un rendu sans voix, dans les mots de la recette du moteur (« Instrumental, warm
        solo piano, lyrical and gentle, no vocals » — `instrumental/SKILL.md`) : ce qu'il dit déjà
        n'est pas répété."""
        style = (style or "").strip()
        if "instrumental" not in style.lower():
            style = f"Instrumental, {style}" if style else "Instrumental"
        if "no vocals" not in style.lower():
            style = f"{style}, no vocals"
        return style

    def _seed(self, sampling: Optional[dict]) -> int:
        """La graine de la card (`sampling['seed']`), sinon `SEED` — le pipeline exige un entier."""
        seed = self.sampling_seed({'options': sampling or {}})
        return self.SEED if seed is None else seed

    # ------------------------------------------------------------------
    # Partition (process `plan`)
    # ------------------------------------------------------------------
    def plan_score(self, model_id: str, prompt: str,
                   progress_callback: Optional[Callable[[int], None]] = None,
                   sampling: Optional[dict] = None) -> str:
        """La partition ABC que le moteur écrit pour *prompt* — l'étape `plan()` de son pipeline,
        appelée seule. `generate(score_path=…)` la reprend par son TEXTE (« Using provided
        score ») : même découpe style/paroles, même graine.

        ⚠ « Le même morceau qu'en un appel » n'est PAS garanti, et n'a pas été mesuré : en un
        appel le rendu suit les jetons d'origine de la partition ; ici elle fait un aller-retour
        texte → jetons (`tokenizer.decode` au plan, `encode` au rendu) qui peut en différer."""
        if not self.is_loaded:
            self.load()
        style, lyrics = split_caption_lyrics(prompt)
        if progress_callback:
            progress_callback(0)
        try:
            planned = self._pipeline.plan(style=style, lyrics=lyrics, cot="full",
                                          seed=self._seed(sampling))
        except Exception as exc:
            logger.exception("Échec de la planification YuE2‑3B")
            raise RuntimeError(f"YuE2 score planning failed: {exc}") from exc
        text = (planned.abc or "").strip()
        if not text:
            raise RuntimeError("YuE2 n'a rendu aucune partition pour cette consigne.")
        if progress_callback:
            progress_callback(100)
        return text

    # ------------------------------------------------------------------
    # Génération
    # ------------------------------------------------------------------
    def generate(
        self,
        model_id: str,
        prompt: str,
        duration: float,
        output_path: str,
        melody_path: Optional[str] = None,
        progress_callback: Optional[Callable[[int], None]] = None,
        on_audio: Optional[Callable] = None,
        score_path: Optional[str] = None,
        sampling: Optional[dict] = None,   # la graine seule : cf. `reads_seed`
        kept=None,                         # contrat commun — ne va qu'avec `melody_path`, refusé
    ) -> str:
        """
        Génère un fichier audio à partir du *prompt*.

        - *model_id* : ignoré (le backend ne gère qu’un seul modèle : YuE2‑3B).
        - *prompt* : texte complet fourni par le compositeur ; on le découpe en
          style (caption) et paroles via :func:`split_caption_lyrics`.
        - *duration* : le moteur ne contrôle pas la durée ; on le consigne dans le log.
        - *melody_path* : non supporté ; une exception est levée si fourni.
        - *progress_callback* : reçoit 0 → 100 % approximatif.
        - *on_audio* : callback ``(numpy.ndarray, int)`` appelé une fois que le
          tableau audio final est disponible.
        """
        # *score_path* (port `reference_score`, 2026-10-01) : une partition ABC est donnée telle
        # quelle au pipeline (`abc=`, « Using provided score ») ; MIDI et MusicXML y sont
        # convertis (`_score_abc`), un autre format refusé en le disant.
        abc = self._score_abc(score_path) if score_path else None
        if melody_path is not None:
            raise ValueError("YuE2‑3B ne supporte pas le paramètre melody_path")

        # Chargement paresseux si nécessaire
        if not self.is_loaded:
            self.load()

        # Découpage du prompt
        style, lyrics = split_caption_lyrics(prompt)
        # SANS PAROLES, LE RENDU EST INSTRUMENTAL (2026-12-20) : le composer n'en donne pas quand la
        # voix n'est pas voulue (`composer/utils/vocals.prepare_prompt`), et la découpe pose alors la
        # seule balise `[instrumental]`. Une partition dont la voix `Vocal` porte des notes était
        # pourtant chantée — la recette du moteur la fait passer dans `Ins` et dit « no vocals » au
        # style (`instrumental_abc`, `instrumental_style`). « Sans paroles » = aucun mot hors des
        # balises de structure (« 最终歌词为空或只有曲式标签 », `instrumental/SKILL.md`).
        if not any(line.strip() and not line.strip().startswith("[")
                   for line in (lyrics or "").splitlines()):
            style = self.instrumental_style(style)
            if abc:
                abc = self.instrumental_abc(abc)

        # Le moteur ne gère pas explicitement la durée ; on le loggue.
        logger.info(
            "[YuE2Backend] durée demandée %.2f s – le moteur ne la contraint pas, il la traite comme borne",
            duration,
        )

        # Progression initiale
        if progress_callback:
            progress_callback(0)

        # Génération via le pipeline vendorisé
        # Le pipeline expose un appel direct (voir README du moteur) :
        #   pipe(style=..., lyrics=..., cot="full", seed=...)
        # La graine de la card, sinon la graine fixe (`SEED`).
        seed = self._seed(sampling)
        # `cot` DÉDUIT de la partition fournie (2026-10-03) : une mélodie sans accords — celle
        # qu'extrait le process `extract_score` d'un cover — se joue en `melody` ; sans partition,
        # ou avec des accords, `full` comme avant.
        cot = cot_for_score(abc) if abc else "full"
        if abc:
            logger.info("[YuE2Backend] partition fournie → cot=%s", cot)
        try:
            # Le pipeline accepte les arguments *style* et *lyrics*.
            song_result = self._pipeline(
                style=style,
                lyrics=lyrics,
                cot=cot,
                seed=seed,
                **({"abc": abc} if abc else {}),
            )
        except Exception as exc:
            logger.exception("Échec de la génération YuE2‑3B")
            raise RuntimeError(f"YuE2 generation failed: {exc}") from exc

        if progress_callback:
            progress_callback(80)

        # Sauvegarde du fichier audio
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        saved_path = song_result.save(output_path)

        # Callback audio (tableau numpy, fréquence d’échantillonnage)
        if on_audio:
            try:
                on_audio(song_result.audio, song_result.sample_rate)
            except Exception:
                logger.exception("Erreur dans le callback on_audio")

        if progress_callback:
            progress_callback(100)

        return str(saved_path)
