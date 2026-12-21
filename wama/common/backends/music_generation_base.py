"""
Contrat de la tâche `text-to-music` — ce que le COMPOSER appelle (`wama/composer/tasks.py`).

Les deux backends musicaux (AudioCraft, audio.cpp) portaient la MÊME signature `generate(...)`
recopiée, sans qu'aucun contrat ne la déclare. Conséquence mesurée le 2026-10-01 : le rôle
`backend` de wama-dev-ai, écrivant le backend de YuE2, ne recevait que le contrat commun
(`load`/`process`) — il a produit un `process(style=, lyrics=)` que le composer n'appelle
jamais. Le contrat de tâche (`backend_inventory.TASK_CONTRACTS`) est ce qui dit au rôle quelle
méthode écrire, et aux deux backends existants ce qu'ils ont en commun.
"""
from abc import abstractmethod
from typing import Callable, Optional, Sequence

from .base import BaseModelBackend


def tagged_lyrics(prompt: str) -> tuple[str, str]:
    """(description, paroles) BRUTES : coupe à la première ligne qui ouvre un tag (`[Verse]`…).
    Sans tag, les paroles sont VIDES — aucune convention de moteur ici (c'est le rôle de
    `split_caption_lyrics`). Lue aussi par la route du prompt (`app_metadata.process_prompt_for`),
    qui traduit et enrichit la description seule : les paroles de l'utilisateur ne passent jamais
    par le LLM (2026-10-04)."""
    lines = (prompt or '').splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith('['):
            return '\n'.join(lines[:i]).strip(), '\n'.join(lines[i:]).strip()
    return (prompt or '').strip(), ''


def split_caption_lyrics(prompt: str) -> tuple[str, str]:
    """
    (caption, lyrics) depuis le prompt unique du composer. La convention de la TÂCHE met la
    DESCRIPTION en tête et les PAROLES dans des sections taguées (`[verse]`, `[chorus]`…) :
    on coupe à la première ligne qui ouvre un tag. Sans tag de paroles → instrumental
    (`[instrumental]` — les paroles sont requises par le moteur, le tag est la convention
    pour ne pas en chanter). Annoncé dans la description du modèle, pas de magie cachée.

    Écrite pour MiniMax-Music3 (`audiocpp_backend`) ; remontée dans le contrat le 2026-10-01 :
    YuE2 attend la même forme (style + paroles en `[Verse]`/`[Chorus]`), et un second backend
    musical ne doit pas réinventer sa découpe.
    """
    caption, lyrics = tagged_lyrics(prompt)
    if lyrics:
        return caption or 'A song.', lyrics
    return caption or 'An instrumental piece.', '[instrumental]'


class MusicGenerationBackend(BaseModelBackend):
    """Génère un fichier audio depuis une consigne — un modèle `text-to-music` du catalogue."""

    #: Paramètres qu'une implémentation ne peut pas IGNORER : elle les suit, ou les REFUSE en le
    #: disant (`refuse_score`). Lus par le contrôle d'un backend proposé
    #: (`backend_proposals.check_source`) : le backend d'ACE-Step proposé le 2026-11-10 passait
    #: l'essai réel sans jamais lire ni la mélodie ni la partition.
    MUST_READ = {'generate': ('melody_path', 'score_path')}
    #: Un moteur de musique RÈGLE la durée (2026-12-06, Fabien : « grise le curseur Durée ») — écrit
    #: sur la fiche par `apply_engine_flags`, lu par la liaison `cap_from` de mode `reads` du
    #: composer. Un moteur qui ne la maîtrise pas redéclare `supports_duration = False` : le
    #: curseur se grise sous lui, raison dite (YuE2).
    supports_duration = True

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `generate()`."""
        return self.generate(**kwargs)

    @abstractmethod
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
        sampling: Optional[dict] = None,
        kept: Optional[Sequence] = None,
    ) -> str:
        """Écrit l'audio généré dans `output_path` et rend ce chemin.

        `model_id`          : identifiant du modèle (dernier segment de sa clé de catalogue) ;
        `prompt`            : la consigne de l'utilisateur, déjà routée (traduite si le modèle
                              l'exige) par le composer — description en tête, paroles éventuelles
                              en sections `[verse]`/`[chorus]` : `split_caption_lyrics(prompt)`
                              les sépare, ne jamais réinventer la découpe ;
        `duration`          : durée visée, en secondes — un moteur qui ne la maîtrise pas la
                              traite comme une borne, et le DÉCLARE (`supports_duration = False`) :
                              le réglage se grise sous lui ;
        `melody_path`       : audio de référence facultatif — un moteur qui ne l'accepte pas le
                              REFUSE en le disant, jamais en l'ignorant ;
        `progress_callback` : reçoit un pourcentage (0-100) ;
        `on_audio`          : facultatif, `(tableau, fréquence)` d'un aperçu pendant le calcul ;
        `score_path`        : partition facultative (ABC, MIDI, MusicXML — port `reference_score`,
                              2026-10-01) — même règle que la mélodie : un moteur qui ne la suit
                              pas la REFUSE en le disant (`refuse_score`), jamais en l'ignorant ;
        `sampling`          : les réglages de TIRAGE de la card (`param_schema.sampling_options` :
                              `temperature`, `seed`, `top_p`, les seuls réglés — 2026-10-22,
                              ex-`temperature` seul), lus par `sampling_temperature/_seed/_top_p`
                              (`{'options': sampling}`, le contrat uniforme). Un moteur qui n'en
                              transmet pas un le DÉCLARE (`default_temperature = None`,
                              `reads_seed = False`, `default_top_p = None`) : sa fiche le dit et
                              le réglage se grise sous lui ;
        `kept`              : la coupe de la card en POINTAGES sur `melody_path` (`[[début, fin],
                              …]`, secondes de la source, `TaskContext.kept_ranges`) — la mélodie
                              reprise est celle de ces plages, bout à bout ; donnée seulement avec
                              `melody_path`. ⚠ LIRE LA MÉLODIE PAR `audio_decode.decode_used` : en
                              mémoire, aucun fichier de la zone (`ROUTE §10.7.14 ⑱`).
        """

    def plan_score(self, model_id: str, prompt: str,
                   progress_callback: Optional[Callable[[int], None]] = None,
                   sampling: Optional[dict] = None) -> str:
        """Écrit la PARTITION (texte ABC) du morceau que `prompt` demande, sans le jouer — le
        process `plan` de la card (ROUTE §10.6, 2026-10-02). `generate(score_path=…)` la suit
        ensuite. ⚠ Les deux appels réunis ne sont PAS garantis identiques à un `generate` seul :
        la partition repasse par son texte entre les deux.

        Réservé aux moteurs qui DÉCLARENT `supports_score_planning` ; les autres n'ont qu'un
        process (le rendu) et le disent ici plutôt que de rendre une partition vide."""
        raise NotImplementedError(
            f"{type(self).__name__} n'écrit pas de partition (`supports_score_planning` non déclaré).")

    @staticmethod
    def refuse_score(score_path: Optional[str], engine: str) -> None:
        """Le refus COMMUN d'une partition par un moteur qui ne la suit pas."""
        if score_path:
            raise ValueError(f"{engine} ne suit pas de partition — choisir un modèle qui la déclare "
                             f"(entrée « Partition », ex. YuE2).")
