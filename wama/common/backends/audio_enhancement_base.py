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

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `enhance()`."""
        return self.enhance(**kwargs)

    @staticmethod
    def read_input(work_audio: str, rate: int, kept=None):
        """Le son que la card EMPLOIE, MONO à `rate` Hz : tableau numpy float32 à UNE dimension
        (`torch.from_numpy(...)` pour un moteur torch). Sous une coupe (`kept`), les plages gardées
        bout à bout ; sans coupe, le fichier entier. UN geste pour les deux cas, par les briques
        communes (`audio_decode.decode_kept`, `decode_audio_at`) — pour un moteur qui travaille en
        mono à une fréquence fixe ; un moteur qui garde la fréquence d'origine lit lui-même
        (`native_audio`). MONO SANS RIEN PERDRE : appelé par la porte (`restore_audio`), le moteur
        reçoit UN canal de la source à la fois, et la porte recompose les canaux.

        Écrit le 2026-12-03 : le rôle `backend` refaisait d'un passage à l'autre la même paire
        d'erreurs — la brique de coupe appelée sans coupe, un tableau pris pour un tenseur."""
        from wama.common.utils.audio_decode import decode_audio_at, decode_kept
        if kept:
            return decode_kept(work_audio, rate, kept, channels=1)[0]
        return decode_audio_at(work_audio, rate)[0]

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
        `output_path`       : chemin absolu du fichier WAV à écrire (son dossier existe) ;
        `progress_callback` : reçoit un pourcentage (0-100) ;
        `kept`              : les plages gardées de la card (sa coupe, `media_cut`) — seules elles
                              sont traitées, bout à bout ; None ou [] : le fichier entier.
                              ⚠ LIRE L'ENTRÉE PAR `self.read_input(work_audio, <fréquence du
                              moteur>, kept)` : tableau numpy float32 MONO à une dimension, déjà
                              à cette fréquence, coupe comprise — ne pas appeler soi-même
                              `decode_kept` (elle REFUSE une coupe absente) ni le lecteur du
                              moteur (il ignore la coupe).

        Un backend qui a d'autres réglages les ajoute en arguments nommés (défaut obligatoire).
        Un son illisible, ou des poids absents, LÈVENT en le disant — jamais un fichier vide, jamais
        un téléchargement au chargement (les poids s'installent par la route)."""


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
        return run_contract(instance, work_audio=source, output_path=dest,
                            progress_callback=callback, kept=kept, **settings)

    from wama.common.utils.media_probe import probe_audio
    channels = int(probe_audio(str(work_audio)).get('channels') or 0)
    if channels <= 1:          # un canal, ou illisible : le moteur lit la source et le dit
        return run(work_audio, output_path, progress_callback)

    import os
    import tempfile

    from wama.common.utils import audio_decode
    # Le dossier de travail à côté de la sortie (même disque) ; retiré quoi qu'il arrive.
    with tempfile.TemporaryDirectory(prefix='wama_channels_',
                                     dir=os.path.dirname(os.path.abspath(output_path))) as folder:
        if mono:
            mix = audio_decode.write_kept(work_audio, None, os.path.join(folder, 'mix.wav'),
                                          channels=1)
            return run(mix, output_path, progress_callback)
        inputs = audio_decode.split_channels(work_audio, folder)
        outputs = []
        for index, source in enumerate(inputs):
            def step(percent, index=index):
                if progress_callback:
                    progress_callback(int((index * 100 + percent) / len(inputs)))
            dest = os.path.join(folder, f'restored_{index}.wav')
            run(source, dest, step)
            outputs.append(dest)
        audio_decode.merge_channels(outputs, output_path)
    return output_path
