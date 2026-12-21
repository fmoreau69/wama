"""
Contrat de la tâche `audio-enhance` — un son → le même son RESTAURÉ (débruité, voix isolée, bande
étendue), écrit dans un fichier.

Écrit le 2026-12-02, pour la raison des autres contrats de tâche (`source_separation_base`,
`midi_extraction_base`) : c'est lui que `backend_inventory.TASK_CONTRACTS` désigne au rôle
`backend` de wama-dev-ai, et lui qui donne à la porte commune sa méthode de travail
(`manager.run_contract`).

D'OÙ ÇA VIENT. La restauration audio de l'Enhancer était le dernier lancement qui ne passait pas
par le modèle : deux moteurs écrits en dur (`run_audio_enhancement` : « deepfilternet », sinon
Resemble), l'identifiant du modèle jeté avant l'appel. Le jour où un troisième modèle
`audio-enhance` est entré au catalogue par la route (`inworld/voice-isolator`), il aurait été
proposé au select et EXÉCUTÉ PAR RESEMBLE sous son nom. Les deux moteurs avaient déjà leur classe
et leur `ENGINE` (2026-09-06) ; il manquait le contrat et la porte par la clé.

LA RÈGLE. Un modèle `audio-enhance` déclare son moteur, un backend de ce contrat déclare le moteur
qu'il pilote, et tout appelant passe par la CLÉ du modèle (`restore_audio`) — l'Enhancer, le
prétraitement du transcriber, la chaîne du converter. Aucun nom de moteur dans un appelant.

Ce que le contrat rend est un FICHIER audio. Ce qu'un moteur sait régler en plus (le mode et la
force de Resemble) se déclare comme arguments NOMMÉS de sa méthode `enhance`, aux noms des réglages
du schéma : la porte ne lui passe que ceux qu'il nomme.

UN CANAL À LA FOIS (2026-12-14). Un moteur de la tâche reçoit un son MONO ; la porte découpe la
source en ses canaux et recompose le son rendu (`restore_audio`) : la sortie a les canaux de la
source, quel que soit le moteur. Le mono voulu par un appelant (`mono=True`) est un geste de la
porte, plus un réglage de moteur.
"""
from abc import abstractmethod
from typing import Callable, Optional, Sequence

from .base import BaseModelBackend


class AudioEnhancementBackend(BaseModelBackend):
    """Restaure un son — un modèle `audio-enhance` du catalogue.

    `process` délègue à la méthode de travail, comme les autres contrats ; l'état de chargement
    reste celui de chaque backend (un moteur sans état persistant en a un honnête)."""

    #: La plus longue durée, en secondes, que le moteur traite d'UN bloc ; au-delà, la porte lui
    #: passe le son par fenêtres qui se recouvrent et recompose le rendu (`windowed`). None : le
    #: moteur traite toute durée lui-même (il découpe déjà, ou sa mémoire ne croît pas avec elle).
    #: Décision de Fabien (2026-12-16) : un moteur qui décode d'un seul bloc saturait la carte sur
    #: une card de 90 s ; la librairie de MossFormer2 nomme elle-même 20 s (`one_time_decode_length`).
    WINDOW_SECONDS: Optional[float] = None

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `enhance()`."""
        return self.enhance(**kwargs)

    def extends_bandwidth(self, **settings) -> bool:
        """Le moteur, avec ces réglages, ÉLARGIT-il la bande du son (il reconstruit des aigus
        absents de l'enregistrement : téléphone, son compressé) ? Alors un son rangé à une fréquence
        plus BASSE que la sienne garde la sienne — un fichier à F Hz ne porte rien au-dessus de
        F/2, et y revenir retirerait exactement ce que le moteur a ajouté (`restore_audio`).
        Non par défaut : un débruiteur rend la fréquence de sa source."""
        return False

    @staticmethod
    def read_input(work_audio: str, rate: int, kept=None):
        """Le son que la card EMPLOIE, MONO à `rate` Hz : tableau numpy float32 à UNE dimension
        (`torch.from_numpy(...)` pour un moteur torch). Sous une coupe (`kept`), les plages gardées
        bout à bout ; sans coupe, le fichier entier. UN geste pour les deux cas, par la brique
        commune (`audio_decode.decode_used`, celle de tout moteur qui reçoit la coupe) — pour un moteur qui travaille en
        mono à une fréquence fixe ; un moteur qui garde la fréquence d'origine lit lui-même
        (`native_audio`). MONO SANS RIEN PERDRE : appelé par la porte (`restore_audio`), le moteur
        reçoit UN canal de la source à la fois, et la porte recompose les canaux.

        Écrit le 2026-12-03 : le rôle `backend` refaisait d'un passage à l'autre la même paire
        d'erreurs — la brique de coupe appelée sans coupe, un tableau pris pour un tenseur."""
        from wama.common.utils.audio_decode import decode_used
        return decode_used(work_audio, rate, kept)[0]

    @abstractmethod
    def enhance(
        self,
        work_audio: str,
        output_path: str,
        progress_callback: Optional[Callable[[int], None]] = None,
        kept: Optional[Sequence] = None,
    ) -> str:
        """Écrit dans `output_path` le son restauré de `work_audio` et rend ce chemin.

        `work_audio`        : chemin absolu du son d'entrée — nommé comme le PORT que les modèles
                              de la tâche déclarent (`inputs_required`), la règle « un port arrive
                              dans l'argument du même nom » (`manager.run_contract`) ;
        `output_path`       : chemin absolu du fichier WAV à écrire (son dossier existe), EN
                              FLOTTANTS (`subtype='FLOAT'`) à la fréquence du moteur : la porte
                              rend ensuite la fréquence et la quantification de la source
                              (`restore_audio`) — un moteur qui écrit en 16 bits fait perdre la
                              profondeur d'une source 24 bits avant qu'elle puisse la rendre ;
        `progress_callback` : reçoit un pourcentage (0-100) ;
        `kept`              : les plages gardées de la card (sa coupe, `media_cut`) — seules elles
                              sont traitées, bout à bout ; None ou [] : le fichier entier.
                              ⚠ LIRE L'ENTRÉE PAR `self.read_input(work_audio, <fréquence du
                              moteur>, kept)` : tableau numpy float32 MONO à une dimension, déjà
                              à cette fréquence, coupe comprise — ne pas appeler soi-même
                              `decode_kept` (elle REFUSE une coupe absente) ni le lecteur du
                              moteur (il ignore la coupe).

        UNE ENTRÉE LONGUE (2026-12-16) : une card dure des minutes, et la mémoire d'un moteur qui
        décode le son d'un SEUL bloc croît avec sa durée — 90 s ont saturé les 24 Go de la carte.
        Un tel moteur DÉCLARE la durée qu'il traite d'un bloc (`WINDOW_SECONDS`, celle que sa
        librairie nomme quand elle en nomme une) : la porte ne lui passe jamais plus, et recompose.
        Ne rien découper soi-même. L'essai joue une minute (`backend_proposals.restored_long`).

        Un backend qui a d'autres réglages les ajoute en arguments nommés (défaut obligatoire).
        Un son illisible, ou des poids absents, LÈVENT en le disant — jamais un fichier vide, jamais
        un téléchargement au chargement (les poids s'installent par la route)."""


def windowed(instance, enhance, work_audio: str, output_path: str, progress_callback=None,
             kept=None) -> str:
    """Appelle `enhance(work_audio=…, output_path=…, progress_callback=…, kept=…)` — tel quel, ou
    par fenêtres de `instance.WINDOW_SECONDS` quand le moteur en déclare une
    (`audio_decode.per_window`) : la coupe s'écrit d'abord bout à bout (`write_kept`), puis chaque
    fenêtre passe sans coupe. Rend `output_path`. UN chemin pour la porte (`restore_audio`) et pour
    l'essai d'une proposition (`backend_proposals.restored_long`)."""
    window = getattr(instance, 'WINDOW_SECONDS', None)
    if not window:
        return enhance(work_audio=work_audio, output_path=output_path,
                       progress_callback=progress_callback, kept=kept)
    import os

    from wama.common.utils import audio_decode
    from wama.common.utils.work_dir import work_dir
    # Les fenêtres et le son gardé : des copies de LECTURE, dans le dossier de travail commun (hors
    # de `media/`, retiré même sur erreur) — jamais à côté de la sortie, qui est chez l'app.
    with work_dir('wama_windows') as folder:
        folder = str(folder)
        source = (audio_decode.write_kept(work_audio, kept, os.path.join(folder, 'kept.wav'),
                                          channels=1, codec='pcm_f32le') if kept else work_audio)
        audio_decode.per_window(
            source, output_path, folder, window,
            lambda piece, dest, step: enhance(work_audio=piece, output_path=dest,
                                              progress_callback=step, kept=None),
            progress_callback)
    return output_path


#: La plus basse fréquence d'échantillonnage qui porte toute la bande AUDIBLE : un fichier à F Hz
#: ne porte rien au-dessus de F/2 (Nyquist), l'oreille entend jusqu'à ~20 kHz. Un fichier à
#: 44,1 ou 48 kHz porte donc tout ; un fichier à 8, 16, 24 ou 32 kHz a perdu ses aigus en étant
#: RANGÉ, pas seulement enregistré (Fabien, 2026-12-14 : « qu'on soit à 44,1 ou 48 kHz, toutes
#: les fréquences passent »).
FULL_BAND_RATE = 40000


def restore_audio(model_key: str, work_audio: str, output_path: str, *, user=None,
                  progress_callback=None, kept=None, mono: bool = False, **settings) -> str:
    """Restaure `work_audio` avec le modèle `model_key` — LA porte de la tâche, pour tout appelant.

    La classe vient de la clé (`backend_instance_for_key` : moteur déclaré ↔ `ENGINE`, une instance
    gardée chargée par classe — DeepFilterNet reste en mémoire d'un fichier au suivant, entre apps),
    la méthode du contrat (`run_contract`) ; `settings` : les réglages de l'élément, par leur nom —
    seuls ceux que le moteur nomme lui arrivent. LÈVE `ModelNotServed` quand rien ne sert la clé.

    LES CANAUX DE LA SOURCE SONT GARDÉS (2026-12-14, Fabien : « on améliore en gardant les
    propriétés de la source »). Les modèles de la tâche travaillent en mono (`read_input`) ; la
    porte leur donne donc UN canal à la fois (`audio_decode.split_channels`) et recompose le son
    rendu avec autant de canaux que la source (`merge_channels`). Jusque-là un son stéréo sortait
    mono : toujours par Resemble Enhance et l'isolateur de voix, au-delà de 10 min par
    DeepFilterNet — rendu tel quel par l'Enhancer et par l'amélioration du son du Converter.
    `mono=True` : l'appelant veut UN canal, le mélange de la source — le fichier de travail du
    transcriber, ramené ensuite à 16 kHz mono pour la reconnaissance, jamais rendu.

    LA FRÉQUENCE ET LA QUANTIFICATION DE LA SOURCE AUSSI (même jour, « Oui fais 1 ») : le moteur
    travaille à SA fréquence (48 kHz pour DeepFilterNet, 44,1 pour Resemble) ; la porte rend le
    son à celle de la source, rééchantillonné sans changer ni hauteur ni durée, et à sa
    quantification (`audio_decode.pcm_codec_for` : 24 bits restent 24 bits). L'outil officiel de
    DeepFilterNet faisait déjà ce retour (`df/enhance.py:88-89`) ; notre intégration ne le faisait
    pas. Une seule exception, déclarée par le moteur : quand il ÉLARGIT la bande
    (`extends_bandwidth`) et que la source est rangée trop bas pour porter toute la bande audible
    (`FULL_BAND_RATE`), le son garde la fréquence du moteur — sinon les aigus reconstruits n'y
    tiendraient pas. Une source à 44,1 ou 48 kHz revient toujours à SA fréquence.

    La porte CHARGE avant le travail (`load(<identifiant du modèle>)`, idempotent par contrat) —
    ce que l'essai d'une proposition fait aussi (`backend_proposals._load_refusal`). Elle ne le
    faisait pas (2026-12-03) : les deux moteurs historiques se chargent eux-mêmes dans `enhance`,
    mais un backend écrit au contrat — `load()`, puis `enhance()` — passait son essai et aurait
    levé « non chargé » à la première card."""
    from wama.common.utils.model_keys import backend_model_id

    from .manager import backend_instance_for_key, run_contract
    instance = backend_instance_for_key(model_key, user)
    if not instance.is_loaded:
        loaded = instance.load(backend_model_id(model_key))
        if not loaded:
            raise RuntimeError(f"« {model_key} » : load() a rendu {loaded!r} — le modèle n'est "
                               "pas chargé (contrat commun : True une fois chargé).")

    def run(source, dest, callback):
        # Par fenêtres quand le moteur ne traite qu'une durée bornée d'un bloc (`windowed`).
        return windowed(instance, lambda **call: run_contract(instance, **call, **settings),
                        source, dest, callback, kept)

    import os

    from wama.common.utils import audio_decode
    from wama.common.utils.media_probe import probe_audio
    from wama.common.utils.work_dir import work_dir
    source = probe_audio(str(work_audio))
    channels = int(source.get('channels') or 0)

    def conform(outputs):
        """Le son rendu (un fichier par canal) à la fréquence et à la quantification de la source
        — rien à faire quand le moteur les a déjà, ou quand la source ne s'est pas laissé sonder."""
        rate = int(source.get('sample_rate') or 0)
        engine_rate = int(probe_audio(outputs[0]).get('sample_rate') or 0)
        if (instance.extends_bandwidth(**settings) and rate < FULL_BAND_RATE
                and engine_rate > rate):
            rate = engine_rate
        audio_decode.merge_channels(outputs, output_path, rate=rate,
                                    codec=audio_decode.pcm_codec_for(source))

    if channels <= 1:          # un canal, ou illisible : le moteur lit la source et le dit
        run(work_audio, output_path, progress_callback)
        if source:
            conform([output_path])
        return output_path
    # Les canaux séparés et le mélange : des copies de LECTURE, dans le dossier de travail commun
    # (hors de `media/`, retiré quoi qu'il arrive).
    with work_dir('wama_channels') as folder:
        folder = str(folder)
        if mono:
            # Le fichier de TRAVAIL du transcriber, jamais rendu : il repart vers 16 kHz mono.
            mix = audio_decode.write_kept(work_audio, None, os.path.join(folder, 'mix.wav'),
                                          channels=1)
            run(mix, output_path, progress_callback)
            return output_path

        def one_channel(heard, index, step):
            dest = os.path.join(folder, f'restored_{index}.wav')
            run(heard, dest, step)
            return dest
        conform(audio_decode.per_channel(work_audio, folder, one_channel, progress_callback))
    return output_path
