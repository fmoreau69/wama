"""
SAM3 Processor for WAMA Anonymizer
Handles image and video segmentation using SAM3 (Segment Anything Model 3)
for prompt-based object blurring.

This module provides the SAM3Processor class which is parallel to the YOLO-based
Anonymize class, enabling text prompt-driven segmentation and blurring.
"""

import os
import gc
import re
import cv2
import torch
import numpy as np
import logging

from PIL import Image

from .detection_base import FrameDetectionBackend
from wama.settings import MODEL_PATHS, AI_MODELS_DIR

logger = logging.getLogger(__name__)


# ⚠⚠ `setup_sam3_hf_environment()` RETIRÉE le 2026-09-07 (demande de Fabien) — elle était le
# DERNIER site à muter un jeton HuggingFace dans l'environnement du processus.
#
# Ce qu'elle faisait, et pourquoi plus rien ne doit le faire :
#   • elle lisait un SECOND exemplaire du jeton dans un fichier `token` du dossier du modèle,
#     alors que le socle en a UN SEUL DOMICILE depuis le 2026-09-02 — `.env`, lu par
#     `load_dotenv()` et promu en `HF_TOKEN` au démarrage (`settings.py`). Deux domiciles pour
#     un secret, c'est un domicile de trop : celui qui n'est pas le bon finit par diverger ;
#   • elle écrivait ce jeton dans le `$HOME` de l'utilisateur (`HfFolder.save_token`) — hors du
#     dépôt, hors de toute déclaration, exactement ce que la règle des poids hors HuggingFace
#     interdit pour les fichiers de modèles ; un secret mérite au moins la même rigueur ;
#   • son bloc de CACHE avait déjà été retiré le 06/09 (SAM3 était le dernier consommateur de
#     `hf_cache_scope`). Il ne restait donc que le jeton — la fonction entière était le résidu.
#
# `huggingface_hub` lit `HF_TOKEN` dans l'environnement : le jeton posé par le socle suffit,
# et le dépôt gated se charge sans que personne ne touche `os.environ`.
# Ne JAMAIS réintroduire de mutation d'environnement ici (ROADMAP §5b).

# ⚠ HISTORIQUE, corrigé le 2026-09-06 — ce bloc prescrivait la bascule `hf_cache_scope`
# au motif que « la lib sam3 n'accepte pas de `cache_dir=` ». Le motif était VRAI et la
# conclusion FAUSSE : la lib accepte `checkpoint_path=` + `load_from_HF=False`, ce qui est
# mieux qu'un `cache_dir=`. La bascule (2026-08-12, après la fuite inter-apps qui vidait le
# squelette olmOCR) était le bon réflexe avec l'information de l'époque ; elle n'a
# simplement jamais été re-mesurée.
#
# Le chargement passe désormais par la 3ᵉ voie (`common/utils/hf_weights.poids_locaux`) :
# on résout les poids DANS le dossier du modèle, on donne un chemin, et l'environnement du
# processus n'est jamais touché — ni durablement, ni « le temps d'un with ». SAM3 était le
# DERNIER consommateur de `hf_cache_scope`.
# Ne JAMAIS revenir à une mutation d'environnement, permanente ou scopée (ROADMAP §5b).


def _sam_root():
    return MODEL_PATHS.get('vision', {}).get('sam') \
        or (AI_MODELS_DIR / 'models' / 'vision' / 'sam')


def load_sam3_image_model():
    """Le modèle IMAGE de SAM3, chargé depuis ses poids LOCAUX — le seul chemin de chargement
    (2026-09-27). Les poids sont résolus dans le dossier du modèle (`poids_locaux`, 3ᵉ voie,
    téléchargés là s'ils manquent) et la lib reçoit un CHEMIN (`load_from_HF=False`) : ni jeton
    au chargement, ni cache partagé, ni environnement touché. Le cam_analyzer appelait
    `build_sam3_image_model()` nu — la lib passait alors par le Hub avec le jeton d'instance.
    """
    import os

    from sam3.model_builder import build_sam3_image_model

    from wama.common.utils.hf_weights import poids_locaux
    snapshot = poids_locaux('facebook/sam3', _sam_root(), patterns=['sam3.pt', 'config.json'])
    return build_sam3_image_model(checkpoint_path=os.path.join(snapshot, 'sam3.pt'),
                                  load_from_HF=False)


def load_sam3_tracker():
    """Le module de SUIVI de SAM3 (2026-11-16) — suivre UN objet désigné par un point ou une boîte,
    d'une image aux suivantes : `(modèle vidéo, tracker)`, depuis les mêmes poids locaux que le
    modèle image (`sam3.pt`, 3ᵉ voie).

    ⚠ MESURÉ le 2026-11-15 sur GPU (extrait de 60 images en 640×480) : le prédicteur vidéo complet
    (`Sam3VideoPredictor`) REFUSE un point sans propagation préalable par texte (« No cached outputs
    found ») ; son module `tracker`, lui, part d'un point — à condition de lui donner la dorsale du
    détecteur, qu'il partage dans le modèle vidéo et ne porte pas seul (`backbone` à None).
    Chargement 25 s, 0,8 s pour le point, 77 ms par image, 5,5 Go en crête."""
    import os

    from sam3.model_builder import build_sam3_video_model

    from wama.common.utils.hf_weights import poids_locaux
    snapshot = poids_locaux('facebook/sam3', _sam_root(), patterns=['sam3.pt', 'config.json'])
    model = build_sam3_video_model(checkpoint_path=os.path.join(snapshot, 'sam3.pt'),
                                   load_from_HF=False).cuda().eval()
    tracker = model.tracker
    if getattr(tracker, 'backbone', None) is None:
        tracker.backbone = model.detector.backbone
    return model, tracker


def sam3_image_processor(image_model, confidence_threshold: float):
    """Le PROCESSEUR image de SAM3 sur `image_model`, avec le SEUIL de l'appelant — la seule
    construction (2026-10-16 ; l'anonymizer et le cam_analyzer construisaient chacun le leur).

    ⚠ Le seuil se PASSE à la librairie, il ne s'applique pas après coup : `Sam3Processor` trie
    ses propres sorties (`_forward_grounding` : `keep = out_probs > self.confidence_threshold`)
    avant de rendre quoi que ce soit, et son défaut est 0,5. Construit nu, il coupait donc à 0,5
    sous un seuil déclaré de 0,3 — chez les deux appelants, où ce 0,3 n'a jamais agi (mesuré au
    code de `sam3` 0.1.2). Le seuil se règle ensuite par `set_confidence_threshold`, prévu par la
    librairie pour ça."""
    from sam3.model.sam3_image_processor import Sam3Processor
    return Sam3Processor(image_model, confidence_threshold=float(confidence_threshold))


def segment_prompts(processor, pil_image, prompts, *, shared_image: bool = False, strict: bool = False) -> list:
    """Les sorties de SAM3 (`masks`, `scores`, `boxes`) de CHAQUE prompt sur UNE image — une liste
    alignée sur `prompts`, None pour un prompt en échec (journalisé). La seule boucle « une image,
    plusieurs prompts » (2026-12-24) : l'anonymizer (`SAM3Processor._segment`, un concept par appel)
    et le cam_analyzer (`SAM3RoadAnalyzer.analyze_frame`, une ligne par marquage) l'écrivaient
    chacun.

    `shared_image` : l'image n'est ENCODÉE qu'une fois (`set_image`, la dorsale), puis chaque prompt
    n'interroge que sa partie texte — la librairie le prévoit (`set_text_prompt` « will erase the
    previous text prompt », `reset_all_prompts` retire prompts et résultats en gardant l'image).
    Défaut False : un encodage par prompt, la forme historique ; le partage s'active quand son A/B
    (`compare_shared_image`) a montré des sorties identiques chez l'appelant.

    `strict` : une erreur REMONTE (l'anonymizer : son image entière échoue, et sa boucle commune le
    dit) ; sinon le prompt en échec rend None et les suivants continuent (le cam_analyzer)."""
    outputs, state = [], None
    for prompt in prompts:
        try:
            if state is None or not shared_image:
                state = processor.set_image(pil_image)
            else:
                processor.reset_all_prompts(state)
            found = processor.set_text_prompt(state=state, prompt=prompt)
            # une copie des RÉFÉRENCES : le prompt suivant réassigne les clés de l'état partagé
            outputs.append({key: found.get(key) for key in ('masks', 'scores', 'boxes')})
        except Exception as error:
            if strict:
                raise
            logger.debug("[SAM3] prompt %r : %s", prompt, error)
            outputs.append(None)
            state = None
    return outputs


def _same_outputs(first, second):
    """`(identiques ?, plus grand écart de score)` de deux sorties de `segment_prompts`."""
    identical, score_diff = True, 0.0
    for one, other in zip(first, second):
        if one is None or other is None:
            identical = identical and one is None and other is None
            continue
        masks_a, masks_b = one.get('masks'), other.get('masks')
        if masks_a is None or masks_b is None or tuple(masks_a.shape) != tuple(masks_b.shape):
            identical = identical and masks_a is None and masks_b is None
            continue
        identical = identical and bool(torch.equal(masks_a, masks_b))
        scores_a, scores_b = one.get('scores'), other.get('scores')
        if scores_a is not None and scores_b is not None and len(scores_a):
            score_diff = max(score_diff, float((scores_a.float() - scores_b.float()).abs().max()))
    return identical, score_diff


def compare_shared_image(processor, pil_image, prompts) -> dict:
    """L'A/B de l'encodage partagé sur UNE image : les deux formes de `segment_prompts`, chronométrées,
    et leurs sorties confrontées prompt par prompt — `identical` (mêmes masques au pixel, mêmes
    nombres de détections), `score_diff` (plus grand écart de score), `separate_s` / `shared_s`.
    Le BRUIT d'abord : la forme historique rejouée à l'identique (`noise_identical`,
    `noise_score_diff`) — un écart du partage ne se lit qu'au-delà de celui du rejeu."""
    import time

    def _timed(shared):
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        start = time.perf_counter()
        found = segment_prompts(processor, pil_image, prompts, shared_image=shared)
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        return found, time.perf_counter() - start

    separate, separate_s = _timed(False)
    replayed, _replayed_s = _timed(False)
    shared, shared_s = _timed(True)
    noise_identical, noise_diff = _same_outputs(separate, replayed)
    identical, score_diff = _same_outputs(separate, shared)
    return {'identical': identical, 'score_diff': round(score_diff, 6),
            'noise_identical': noise_identical, 'noise_score_diff': round(noise_diff, 6),
            'separate_s': round(separate_s, 4), 'shared_s': round(shared_s, 4)}


class SAM3Processor(FrameDetectionBackend):
    """
    SAM3-based processor for prompt-driven object segmentation and blurring.

    This class provides similar functionality to the YOLO-based Anonymize class,
    but uses SAM3 (Segment Anything Model 3) for text prompt-based segmentation.

    Args:
        source_dir: Custom input directory (defaults to `anonymizer/input` under MEDIA_ROOT,
                    read at call time — `DetectionBackend.working_dirs`)
        destination_dir: Custom output directory (defaults to `anonymizer/output`, likewise)

    Usage (détection seule depuis le 2026-10-04 — le floutage se joue depuis le document) :
        processor = SAM3Processor()
        processor.load_model('auto')
        doc = processor.detect(media_path='/path/to/video.mp4', sam3_prompt='face, license plate')
    """

    def __init__(self, source_dir=None, destination_dir=None):
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        logger.info(f"[SAM3] Using device: {self.device}")
        print(f"[SAM3] Using device: {self.device}")

        self.source, self.destination = self.working_dirs(source_dir, destination_dir)

        self.input_path = None

        # Model instances (lazy loaded)
        self.image_model = None
        self.image_processor = None
        self.video_predictor = None
        self.video_model = None
        self.tracker = None
        self._model_loaded = False

        # Processing settings
        self.text_prompt = ""
        self.confidence_threshold = 0.3


    # ── Contrat commun (BaseModelBackend) ────────────────────────────────────
    # Repli d'empreinte si la mesure autour du chargement n'est pas concluante.
    # 3 Go = ce que le catalogue AIModel déclare pour SAM3 (model_registry).
    #: Moteur piloté (contrat commun). ⚠ Déclaré le 2026-09-06 : cette classe vit HORS
    #: du paquet `backends/`, donc le registre ne la voit pas et l'invariant « tout
    #: backend concret déclare ENGINE » ne pouvait pas la rattraper — angle mort mesuré
    #: ce jour. La déclaration est posée MAINTENANT pour que le déplacement à venir
    #: n'ait plus qu'à déplacer.
    ENGINE = 'sam3'
    REQUIRED_PACKAGES = ['sam3']
    recommended_vram_gb = 3

    @property
    def is_loaded(self) -> bool:
        return self._model_loaded

    def unload(self) -> None:
        """
        Libère les modèles SAM3 (et la réservation VRAM, via l'enveloppe du contrat commun).

        `cleanup()` reste le point d'entrée historique : il libère EN PLUS le writer vidéo.
        """
        if not self._model_loaded and self.image_model is None and self.tracker is None:
            return
        self.image_model = None
        self.image_processor = None
        self.video_predictor = None
        self.video_model = None
        self.tracker = None
        self._model_loaded = False
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        logger.info("[SAM3] Models unloaded ✓")

    # `load_model(model_type, **kwargs)` (nom historique, hérité de DetectionBackend) délègue ICI.
    def load(self, model_type='auto', **kwargs) -> bool:
        """
        Load SAM3 model for image or video processing.

        Args:
            model_type: 'image', 'video', or 'auto' (detects based on input)
            **kwargs: Additional arguments passed to model builder

        Raises:
            ImportError: If SAM3 is not installed
            RuntimeError: If model loading fails
        """
        if self._model_loaded:
            logger.info("[SAM3] Model already loaded")
            return True

        # Token HF (global, inoffensif) — la bascule du CACHE, elle, est confinée ci-dessous.

        try:
            if model_type == 'tracker':
                # Le SUIVI d'un objet désigné (2026-11-16) : le module de suivi seul, sans le
                # processeur image — une boucle de suivi ne détecte rien par texte.
                logger.info("[SAM3] Loading tracker...")
                self.video_model, self.tracker = load_sam3_tracker()
                self._model_loaded = True
                return True
            # Note: We only import the image model as video predictor requires 'triton' (Linux only)
            if model_type in ['image', 'auto']:
                logger.info("[SAM3] Loading image model...")
                print("[SAM3] Loading image model...")
                # 3ᵉ VOIE (2026-09-06) — remplace la bascule d'environnement `hf_cache_scope`,
                # dont SAM3 était le DERNIER consommateur. On résout les poids nous-mêmes DANS
                # le dossier du modèle, puis on donne à la lib un CHEMIN. L'environnement du
            # processus n'est jamais touché.
                #
                # ⚠ Le commentaire d'en-tête de ce fichier affirmait « la lib sam3 n'accepte pas
                # de `cache_dir=` » — exact, mais elle accepte MIEUX : `checkpoint_path=` +
                # `load_from_HF=False` (signature vérifiée dans `sam3/model_builder.py`). La
                # bascule n'était donc pas imposée par la lib, seulement par ce qu'on croyait
                # d'elle. *Une contrainte non re-mesurée devient une habitude.*
                #
                # Ce que la bascule laissait passer : elle restaure l'environnement, JAMAIS les
                # fichiers — tout ce que HF téléchargeait pendant la fenêtre (sous-dépendances
                # comprises) restait dans `vision/sam/`. C'est le mécanisme exact qui a déposé
                # `timm/resnet18` dans le dossier de table-transformer.
                # (Corps extrait le 2026-09-27 dans `load_sam3_image_model`, que le cam_analyzer
                # appelle aussi : un seul chargement de SAM3.)
                self.image_model = load_sam3_image_model()
                # Le seuil de CE moteur passé à la librairie (`sam3_image_processor`) : construit
                # nu, le processeur coupait à 0,5 et `confidence_threshold` (0,3) n'agissait pas.
                self.image_processor = sam3_image_processor(self.image_model,
                                                            self.confidence_threshold)
                logger.info("[SAM3] Image model loaded successfully")
                print("[SAM3] Image model loaded successfully")

            # Note: Video predictor requires 'triton' which is not available on Windows.
            # We use the image processor for frame-by-frame video processing instead.
            if model_type == 'video':
                logger.warning("[SAM3] Video predictor not available on Windows (requires triton)")
                logger.warning("[SAM3] Using image processor for frame-by-frame video processing")
                print("[SAM3] Video predictor not available, using image processor for videos")
                # Ensure image model is loaded for video processing
                if self.image_model is None:
                    self.load_model('image')

            self._model_loaded = True
            return True

        except ImportError as e:
            error_msg = f"SAM3 not installed. Install with: pip install sam3\nError: {e}"
            logger.error(error_msg)
            raise ImportError(error_msg)
        except Exception as e:
            error_msg = f"Failed to load SAM3 model. Check HuggingFace authentication.\nError: {e}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

    def _ensure_image_model(self):
        """Load image model if not already loaded."""
        if self.image_model is None or self.image_processor is None:
            self.load_model('image')

    def _ensure_video_model(self):
        """Load model for video processing.
        Since video predictor requires triton (not available on Windows),
        we use the image model for frame-by-frame processing.
        """
        if self.image_model is None or self.image_processor is None:
            self.load_model('image')

    def concepts(self):
        """Le prompt découpé en CONCEPTS — SAM3 n'en segmente qu'un par appel.

        ⚠⚠ MESURÉ le 2026-09-23 sur une photo réelle, même image, même modèle chargé une
        fois, seul le prompt changeant :

            'face'                                        → 3 masques (0.93, 0.89, 0.88)
            'faces'                                       → 3 masques
            'human face'                                  → 3 masques
            'all human faces'                             → 0 masque   ← le quantificateur
            'face and person'                             → 1 masque (0.60, dégradé)
            'faces and license plates'                    → 0 masque   ← la conjonction
            'all human faces and vehicle license plates'  → 0 masque
            'Detect faces and license plates.'            → 0 masque   ← ce qui était envoyé

        SAM3 ancre UN groupe nominal simple. Une conjonction, un quantificateur (« all ») ou
        un verbe (« detect », « blur ») le font échouer SILENCIEUSEMENT : 0 masque, aucune
        erreur, une image de sortie identique à l'entrée. C'est ce qui a rendu l'anonymisation
        du 23/09 vide sans que rien ne le signale.

        Le contrat est donc : **une LISTE de concepts**, séparés par des virgules (ou par
        « and », toléré parce que c'est ce que les modèles écrivent spontanément), chacun
        segmenté à part et les masques réunis. C'est déjà la forme du cam_analyzer, dont les
        prompts SAM3 sont une liste itérée un par un.
        """
        from wama.common.backends.detection_base import prompt_concepts
        return prompt_concepts(self.text_prompt)

    def _segment(self, pil_image):
        """Masques de TOUS les concepts du prompt sur une image — un appel SAM3 par concept.
        Rend `(masques, scores, concepts)` : le concept est le libellé de la détection."""
        masks, scores, labels = [], [], []
        concepts = self.concepts()
        for concept, output in zip(concepts, segment_prompts(self.image_processor, pil_image, concepts,
                                                                    strict=True)):
            found = output.get("masks")
            if found is None:
                found = []
            raw_scores = output.get("scores")
            values = list(raw_scores) if raw_scores is not None else []
            for i, mask in enumerate(found):
                masks.append(mask)
                scores.append(values[i] if i < len(values) else 1.0)
                labels.append(concept)
        return masks, scores, labels

    # ── Détection image par image (boucle commune : `FrameDetectionBackend`, 2026-10-10) ──
    # Le process « DÉTECTION » par SAM3 (2026-10-04) : les contours de ce que le prompt nomme,
    # frame par frame, en document `detections` — que le process « Floutage » relit. Rien n'est
    # flouté ici. SAM3 segmente image par image (le prédicteur vidéo exige triton) : les
    # détections n'ont pas de PISTE ; l'interpolation les relie par leur position.
    # La boucle sur le média vivait ICI jusqu'au 2026-10-10 ; elle est montée dans la base pour
    # que RT-DETR, EgoBlur… ne la recopient pas. Ne restent que ce qui est propre à SAM3.

    def prepare(self, **kwargs) -> None:
        """Le prompt (`prompt_of` : la part que l'ensemble lui confie, sinon `sam3_prompt`), puis
        le modèle image."""
        # Un prompt REÇU, même vide, prime : l'instance sert d'un appel à l'autre, et un vide ne
        # doit jamais reprendre la demande précédente (il se refuse, ci-dessous).
        if 'prompt' in kwargs or 'sam3_prompt' in kwargs:
            self.text_prompt = self.prompt_of(**kwargs)
        if not self.text_prompt or not self.text_prompt.strip():
            raise ValueError("SAM3 requires a text prompt. Please provide 'sam3_prompt' parameter.")
        self.input_path = kwargs.get('media_path', self.input_path)
        self._ensure_image_model()
        logger.info(f"[SAM3] Detecting with concept(s): {self.concepts()}")

    def threshold_for(self, **kwargs) -> float:
        """SAM3 garde SON seuil (`confidence_threshold`) : le seuil de la card est celui des
        détecteurs à classes, ses scores n'ont pas la même échelle."""
        return self.confidence_threshold

    def requested_classes(self, **kwargs) -> list:
        """Aucun filtre : les CONCEPTS du prompt sont la demande (et le libellé des détections)."""
        return []

    def output_tag(self) -> str:
        return 'sam3'

    def document_meta(self, **kwargs) -> dict:
        return {'engine': 'sam3', 'models': ['sam3'], 'prompt': self.text_prompt}

    def detect_frames(self, images, threshold: float) -> list:
        """Les contours de chaque concept du prompt, image par image (BGR OpenCV)."""
        from wama.common.utils import detections as dets
        results = []
        for bgr in images:
            masks, scores, labels = self._segment(
                Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
            found = []
            for i, mask in enumerate(masks):
                score = float(scores[i]) if i < len(scores) else 1.0
                if score < threshold:
                    continue
                polygons = dets.mask_to_polygons(self._convert_mask_to_numpy(mask, bgr.shape[:2]))
                if not polygons:
                    continue
                found.append(dets.detection(box=dets.box_of_polygons(polygons), label=labels[i],
                                            conf=score, polygons=polygons))
            results.append(found)
        return results

    def object_masks(self, image, prompt: str) -> list:
        """Le masque de SAM3 lui-même : ses trous (entre les pieds d'une chaise) sont perdus dans un contour."""
        self.prepare(prompt=prompt)
        masks, scores, _labels = self._segment(Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))
        return [(self._convert_mask_to_numpy(mask, image.shape[:2]), float(score))
                for mask, score in zip(masks, scores) if float(score) >= self.threshold_for()]

    # ── Le SUIVI d'un objet désigné (2026-11-16, la page de correction des détections) ─────────
    #: Ce moteur sait suivre un objet désigné par un point ou une boîte (`track_object`) — le
    #: drapeau qu'une glu lit avant de le demander (patron `supports_text_positions`).
    supports_object_tracking = True
    #: Une TRANCHE de suivi, en images : la fenêtre chargée d'un coup (toutes ses images vont en
    #: mémoire à 1008 px de côté — 60 images tenaient en 5,5 Go).
    TRACK_WINDOW = 90

    def track_object(self, media_path: str, frame: int, *, point=None, box=None,
                     count: int = 0, reverse: bool = False) -> list:
        """Suit l'objet désigné sur l'image `frame` de `media_path` — par un `point` `(x, y)` ou
        une `box` `[x1, y1, x2, y2]`, en PIXELS du média — sur `count` images (défaut
        `TRACK_WINDOW`), vers l'avant ou vers l'arrière (`reverse`). Rend `[{'i', 'box'}]` dans
        l'ordre du suivi, l'image désignée d'abord ; `box` est None là où l'objet n'est pas vu.
        Une IMAGE fixe rend sa seule image : la segmentation de l'objet cliqué.

        Une tranche à la fois : la fenêtre est écrite en images dans un dossier jetable (la
        librairie charge TOUTES les images d'une vidéo en mémoire — un fichier entier n'y tient
        pas), et l'appelant enchaîne les tranches en redonnant la dernière boîte vue."""
        import shutil
        import tempfile

        from wama.common.utils.video_utils import is_image
        if self.tracker is None:
            raise RuntimeError("SAM3 : le module de suivi n'est pas chargé (load('tracker'))")
        if (point is None) == (box is None):
            raise ValueError("un point OU une boîte désigne l'objet")
        count = max(1, int(count or self.TRACK_WINDOW))
        frame = max(0, int(frame))
        folder = tempfile.mkdtemp(prefix='wama_sam3_track_')
        try:
            if is_image(media_path):
                image = cv2.imread(media_path)
                if image is None:
                    raise RuntimeError(f"image illisible : {os.path.basename(media_path)}")
                images, first = [image], 0
                frame = 0
            else:
                first = max(0, frame - count + 1) if reverse else frame
                images = self._read_frames(media_path, first,
                                           frame - first + 1 if reverse else count)
            if not images or frame - first >= len(images):
                return []
            height, width = images[0].shape[:2]
            for n, image in enumerate(images):
                cv2.imwrite(os.path.join(folder, f'{n:05d}.jpg'), image,
                            [cv2.IMWRITE_JPEG_QUALITY, 92])
            local = frame - first
            found = {}
            with torch.inference_mode(), torch.autocast('cuda', dtype=torch.bfloat16):
                state = self.tracker.init_state(video_path=folder)
                if point is not None:
                    prompt = {'points': [[point[0] / width, point[1] / height]], 'labels': [1]}
                else:
                    prompt = {'box': torch.tensor([box[0] / width, box[1] / height,
                                                   box[2] / width, box[3] / height]),
                              'points': torch.zeros(0, 2),
                              'labels': torch.zeros(0, dtype=torch.int32)}
                _idx, _ids, _low, masks = self.tracker.add_new_points_or_box(
                    state, frame_idx=local, obj_id=1, **prompt)
                found[local] = self._mask_box(masks[0])
                if len(images) > 1:
                    for step in self.tracker.propagate_in_video(
                            state, start_frame_idx=local, max_frame_num_to_track=None,
                            reverse=reverse, tqdm_disable=True, propagate_preflight=True):
                        found[int(step[0])] = self._mask_box(step[3][0])
            return [{'i': first + n, 'box': found[n]} for n in sorted(found, reverse=reverse)]
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def _read_frames(media_path: str, first: int, count: int) -> list:
        """`count` images de la vidéo à partir de `first`, lues par OpenCV — comme la détection
        les a lues : les indices sont ceux du document de détections."""
        capture = cv2.VideoCapture(media_path)
        try:
            if first:
                capture.set(cv2.CAP_PROP_POS_FRAMES, first)
            images = []
            while len(images) < count:
                ok, image = capture.read()
                if not ok:
                    break
                images.append(image)
            return images
        finally:
            capture.release()

    @staticmethod
    def _mask_box(mask):
        """La boîte `[x1, y1, x2, y2]` (pixels entiers) d'un masque de suivi — None s'il est vide
        (l'objet n'est pas vu sur cette image)."""
        seen = (mask.squeeze() > 0)
        if not bool(seen.any()):
            return None
        rows = torch.where(seen.any(dim=1))[0]
        cols = torch.where(seen.any(dim=0))[0]
        return [int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1]

    def detect(self, **kwargs) -> dict:
        doc = super().detect(**kwargs)
        if not doc['frames']:
            # Un prompt que SAM3 n'ancre pas rend 0 masque SANS erreur : le dire, sinon
            # l'échec est invisible (le floutage rendrait le média tel quel).
            logger.warning(f"[SAM3] AUCUN masque — rien ne sera flouté. Concepts: {self.concepts()}")
        return doc

    def _convert_mask_to_numpy(self, mask, target_shape):
        """
        Convert a SAM3 mask to numpy array suitable for blurring.

        Args:
            mask: SAM3 output mask (torch tensor or numpy array)
            target_shape: Target (height, width) tuple

        Returns:
            numpy array with shape matching target, values 0-255
        """
        # Convert tensor to numpy
        if torch.is_tensor(mask):
            mask = mask.cpu().numpy()

        # Ensure mask is 2D
        if mask.ndim == 3:
            mask = mask.squeeze()
        if mask.ndim == 4:
            mask = mask.squeeze(0).squeeze(0)

        # Convert to uint8 (0-255 range)
        if mask.max() <= 1.0:
            mask = (mask * 255).astype(np.uint8)
        else:
            mask = mask.astype(np.uint8)

        # Resize to target shape if needed
        if mask.shape[:2] != target_shape:
            mask = cv2.resize(mask, (target_shape[1], target_shape[0]),
                            interpolation=cv2.INTER_LINEAR)

        return mask

    def cleanup(self):
        """Release all resources and models."""
        logger.info("[SAM3] Cleaning up resources...")

        # Modèles + VRAM : passe par unload() (contrat commun) pour que la réservation
        # au gouverneur soit LIBÉRÉE, et pas seulement les références Python.
        self.unload()

        logger.info("[SAM3] Cleanup complete")
