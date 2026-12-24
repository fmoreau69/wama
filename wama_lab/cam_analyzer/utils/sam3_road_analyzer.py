"""
SAM3 road markings analyzer for cam_analyzer (Phase Avancée).

Detects road markings (stop lines, pedestrian crossings) using SAM3 text prompts,
and optionally produces road-area masks as a fallback when no BDD100K YOLO model is
configured.

Results are stored in DetectionFrame.detections as:
  {'type': 'sam3_marking', 'label': 'stop_line'|str, 'prompt': str,
   'bbox': [x1,y1,x2,y2], 'confidence': float, 'class_name': str,
   'track_id': None, 'proximity': 0.0}

  {'type': 'road_mask', 'class_name': 'drivable area (sam3)',
   'polygon': [[x,y],...], 'confidence': float}

The SAM3 inference is CPU/GPU agnostic and only runs on frames that fall inside
GPS-gated intersection windows (see tasks.py for the window pre-computation).
"""
import gc
import logging

import cv2
import numpy as np

logger = logging.getLogger(__name__)

# ─── Default prompts ──────────────────────────────────────────────────────────

DEFAULT_MARKING_PROMPTS = [
    {'label': 'stop_line', 'prompt': 'white stop line painted on road surface'},
    {'label': 'crossing',  'prompt': 'pedestrian crossing zebra stripes on road'},
    # Rangée de triangles blancs en travers de la chaussée (ralentisseur, « dents de requin ») :
    # sans ce prompt, SAM3 la rendait sous `crossing` — mesuré le 2026-09-29, frames 7164/7170 —
    # et l'agrégation monde la calait sur l'axe des passages piétons.
    {'label': 'shark_teeth', 'prompt': 'row of white triangles painted across the road'},
]

DEFAULT_ROAD_PROMPT = 'drivable road surface area in front of the vehicle'

#: Seuil de PRODUCTION des marquages. ⚠ Il valait 0.30 depuis la création du module (2026-03-26,
#: `10e6d5a3`) et n'a JAMAIS agi : le processeur de la librairie, construit sans seuil, coupait
#: lui-même à 0,5 avant de rendre ses masques (`common.backends.sam3_processor.sam3_image_processor`,
#: mesuré le 2026-10-16). Tous les réglages et toutes les sessions validés l'ont donc été à 0,5 :
#: c'est la valeur ÉCRITE ici, pour que rien ne change. Descendre (0,30 était l'intention d'origine)
#: est une décision à MESURER — le diagnostic `sam3_test_frame_task` (seuil 0 = tout) montre
#: désormais vraiment ce que SAM3 voit sous 0,5.
#: MESURÉ le 2026-10-17 (4da52df3, caméra avant, 42 images de 14 passages en intersection) : 0,30
#: fait passer les marquages de 160 à 361. Les 155 `stop_line` ajoutées sont des lignes de rive ou
#: d'axe et des flèches d'îlot (aucune vraie ligne d'arrêt sur les incrustations relues) ; les 46
#: `crossing` ajoutés sont surtout des bandes réelles de passages déjà vus au-dessus de 0,5 dans la
#: même image. Gain marginal, bruit doublé : on GARDE 0,50 (CHANGELOG du 2026-10-17).
CONFIDENCE_THRESHOLD = 0.50


def _as_seq(x):
    """[] si None, sinon x tel quel (liste OU Tensor). Évite `x or []` qui lève
    « Boolean value of Tensor is ambiguous » quand x est un Tensor SAM3."""
    return [] if x is None else x

# Polygon simplification: epsilon = ratio × perimeter
POLY_EPSILON_RATIO = 0.005


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _to_numpy(mask, target_hw: tuple) -> np.ndarray:
    """Convert SAM3 mask (tensor or ndarray) to uint8 binary at target size."""
    try:
        import torch
        if torch.is_tensor(mask):
            mask = mask.cpu().numpy()
    except ImportError:
        pass
    mask = np.asarray(mask)
    if mask.ndim == 3:
        mask = mask.squeeze()
    if mask.ndim == 4:
        mask = mask.squeeze(0).squeeze(0)
    if mask.max() <= 1.0:
        mask = (mask * 255).astype(np.uint8)
    else:
        mask = mask.astype(np.uint8)
    if mask.shape[:2] != target_hw:
        mask = cv2.resize(mask, (target_hw[1], target_hw[0]),
                          interpolation=cv2.INTER_LINEAR)
    return mask


def _mask_to_polygon(mask_np: np.ndarray) -> list:
    """Largest simplified contour of a binary mask → [[x,y], ...]."""
    binary = (mask_np > 127).astype(np.uint8) * 255
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    largest = max(contours, key=cv2.contourArea)
    perimeter = cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, POLY_EPSILON_RATIO * perimeter, True)
    pts = approx.squeeze()
    if pts.ndim == 1:          # single point
        return []
    return pts.tolist()


def _mask_to_bbox(mask_np: np.ndarray) -> list:
    """Return [x1, y1, x2, y2] from binary mask, or [0,0,0,0]."""
    binary = (mask_np > 127).astype(np.uint8)
    rows = np.any(binary, axis=1)
    cols = np.any(binary, axis=0)
    if not rows.any():
        return [0, 0, 0, 0]
    r0, r1 = np.where(rows)[0][[0, -1]]
    c0, c1 = np.where(cols)[0][[0, -1]]
    return [int(c0), int(r0), int(c1), int(r1)]


def arbitrate_labels(entries, masks, min_overlap=0.5):
    """Un même marquage rendu par DEUX prompts (des triangles vus comme « triangles » ET comme
    « passage piéton ») → ne garder que le label le plus sûr.

    Les prompts sont interrogés indépendamment : rien ne les empêchait de revendiquer les mêmes
    pixels. Deux masques de labels DIFFÉRENTS dont l'intersection couvre au moins `min_overlap`
    du plus petit sont le même objet : le moins confiant est écarté. Deux masques du MÊME label
    ne sont pas touchés (comportement historique). `entries` et `masks` (booléens HxW) sont
    alignés. Rend (entrées gardées, {(label gardé, label écarté): n})."""
    order = sorted(range(len(entries)), key=lambda i: -(entries[i].get('confidence') or 0.0))
    kept, dropped = [], {}
    areas = [int(m.sum()) for m in masks]
    for i in order:
        rival = None
        for j in kept:
            if entries[j].get('label') == entries[i].get('label'):
                continue
            small = min(areas[i], areas[j])
            if small and int(np.logical_and(masks[i], masks[j]).sum()) >= min_overlap * small:
                rival = j
                break
        if rival is None:
            kept.append(i)
        else:
            key = (entries[rival].get('label'), entries[i].get('label'))
            dropped[key] = dropped.get(key, 0) + 1
    return [entries[i] for i in sorted(kept)], dropped


# ─── Main class ──────────────────────────────────────────────────────────────

#: Sources des zones de REPRISE d'une ligne SAM3 (2026-12-24) : là où la passe de base l'a trouvée
#: (`detected`), là où un repère de la carte est dans le champ de la caméra (`map` — aujourd'hui les
#: passages piétons segmentés sur l'orthophoto, `ortho_markings.crossing_view_spans`).
RESAMPLE_ZONE_SOURCES = ('detected', 'map')


def resample_lines(prompts) -> list:
    """Les lignes de prompts qui demandent une REPRISE (Fabien, 2026-12-24 : « la fréquence de la
    source ou une décimation à régler pour les zones d'intérêt, et pas forcément que les passages
    piétons ») : `[{'label', 'step', 'zones'}]` — `step` = une image sur N de la SOURCE (1 = toutes),
    `zones` ⊂ `RESAMPLE_ZONE_SOURCES` (« détectée » par défaut). Une ligne sans pas n'en demande pas :
    c'est ce qui épargne les lignes coûteuses et inutiles image par image."""
    out = []
    for pd in prompts or ():
        try:
            step = int(pd.get('resample_step') or 0)
        except (TypeError, ValueError):
            step = 0
        if step < 1 or not (pd.get('prompt') or '').strip():
            continue
        zones = [z for z in (pd.get('resample_zones') or ['detected']) if z in RESAMPLE_ZONE_SOURCES]
        out.append({'label': pd.get('label', 'marking'), 'step': step, 'zones': zones or ['detected']})
    return out


def resample_zones(line, found_times, margin_s, map_spans=()) -> list:
    """Les zones de reprise d'UNE ligne, en secondes de la source, fusionnées : autour de chaque
    instant où la passe de base l'a trouvée (± `margin_s`, l'écart entre deux images de base —
    `wama_data.core.segmentation.around`), et les plages où un repère de la carte est en vue."""
    from wama.common.utils.intervals import merge_intervals
    from wama_data.core.segmentation import around
    spans = []
    if 'detected' in line['zones']:
        spans += [[s['start'], s['end']] for s in around(sorted(found_times), -margin_s, margin_s)]
    if 'map' in line['zones']:
        spans += [list(span) for span in map_spans or ()]
    return merge_intervals(spans, tol=1e-6)


class SAM3RoadAnalyzer:
    """
    Wraps the SAM3 image model for road-marking and road-area detection.

    Args:
        marking_prompts : List of {label, prompt} dicts for road markings.
                          Defaults to stop_line + pedestrian crossing.
        road_fallback   : If True, also produce a road_mask entry per frame
                          (when the caller has no YOLO BDD100K model).
        device          : 'cuda' or 'cpu'.
        arbitrate       : ⚑ sam3_label_arbitration — one marking claimed by two prompts keeps
                          the most confident label (`arbitrate_labels`). Counts accumulate in
                          `self.arbitrated` for the console.
        shared_image    : ⚑ sam3_shared_encoding — the frame is encoded ONCE for all prompts
                          (`common.backends.sam3_processor.segment_prompts`).
    """

    def __init__(self, marking_prompts=None, road_fallback: bool = False,
                 device: str = 'cuda', arbitrate: bool = True, shared_image: bool = False):
        self.marking_prompts = marking_prompts or DEFAULT_MARKING_PROMPTS
        self.road_fallback   = road_fallback
        self.device          = device
        self.arbitrate       = arbitrate
        self.shared_image    = shared_image
        self.arbitrated      = {}     # {(kept label, dropped label): n}, all frames together
        self._processor      = None   # Sam3ImageProcessor instance

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def load(self):
        """Load SAM3 image model. Must be called before analyze_frame()."""
        # Env setup BEFORE any SAM3 import (AGENTS.md: env vars avant imports HF)
        # ⚠ Plus rien à préparer : le jeton HF a UN SEUL domicile (.env -> settings), et le
        # cache n''est jamais muté. L''appel de préparation a été retiré le 2026-09-07.

        try:
            # MÊME chargement que la brique commune (2026-09-27) : poids LOCAUX, par chemin —
            # l'appel nu `build_sam3_image_model()` passait par le Hub (jeton d'instance, cache
            # partagé) au lieu du dossier du modèle (`ROADMAP §17` : le 2ᵉ wrapper SAM3).
            # MÊME construction du processeur (2026-10-16) : le seuil lui est PASSÉ — construit
            # nu, il coupait à 0,5 et `CONFIDENCE_THRESHOLD` n'agissait pas.
            from wama.common.backends.sam3_processor import (load_sam3_image_model,
                                                             sam3_image_processor)
            image_model = load_sam3_image_model()
            self._processor = sam3_image_processor(image_model, CONFIDENCE_THRESHOLD)
            logger.info("[SAM3RoadAnalyzer] Model loaded")
        except ImportError as e:
            raise ImportError(f"SAM3 not installed. pip install sam3\n{e}")
        except Exception as e:
            raise RuntimeError(f"SAM3 model loading failed: {e}")

    def unload(self):
        """Release SAM3 from memory."""
        import torch
        self._processor = None
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        logger.info("[SAM3RoadAnalyzer] Model unloaded")

    # ── Inference ─────────────────────────────────────────────────────────────

    def _lines(self) -> list:
        """Les lignes de prompts interrogées : celles qui portent un prompt."""
        return [pd for pd in self.marking_prompts if (pd.get('prompt') or '').strip()]

    def _texts(self) -> list:
        """Les prompts texte de l'image, la route en dernier quand elle est demandée."""
        texts = [pd['prompt'].strip() for pd in self._lines()]
        if self.road_fallback:
            texts.append(DEFAULT_ROAD_PROMPT)
        return texts

    def compare_encoding(self, frame_bgr: np.ndarray) -> dict:
        """⚑ sam3_shared_encoding — l'A/B sur UNE image (`compare_shared_image`) : encodage par
        prompt contre encodage partagé, sorties confrontées et chronométrées."""
        if self._processor is None:
            return {}
        from PIL import Image
        from wama.common.backends.sam3_processor import compare_shared_image
        self._processor.set_confidence_threshold(CONFIDENCE_THRESHOLD)
        pil_frame = Image.fromarray(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB))
        return compare_shared_image(self._processor, pil_frame, self._texts())

    def analyze_frame(self, frame_bgr: np.ndarray, min_confidence: float = None) -> list:
        """
        Run SAM3 on a single BGR frame (numpy array).

        min_confidence : seuil de rejet (défaut = CONFIDENCE_THRESHOLD) ; passer 0.0
        pour tout retourner (outil de diagnostic « test SAM3 sur une image »).

        Returns a list of detection dicts ready to append to DetectionFrame.detections.
        Each dict is one of:

          Road marking (stop line / crossing / custom):
            {'type': 'sam3_marking', 'label': str, 'prompt': str,
             'bbox': [x1,y1,x2,y2], 'confidence': float,
             'class_name': str,  'track_id': None, 'proximity': 0.0}

          Road mask fallback (type matches RoadSegmenter output so it's picked up
          by IntersectionAnalyzer._classify_post_stop_v2):
            {'type': 'road_mask', 'class_name': 'drivable area (sam3)',
             'polygon': [[x,y],...], 'confidence': float}
        """
        if self._processor is None:
            return []

        from PIL import Image

        thr = CONFIDENCE_THRESHOLD if min_confidence is None else float(min_confidence)
        # Le seuil de CET appel va à la librairie, qui trie avant de rendre : sans lui, un
        # diagnostic à 0 (« tous les masks ») ne voyait rien sous 0,5.
        self._processor.set_confidence_threshold(thr)
        frame_rgb  = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        pil_frame  = Image.fromarray(frame_rgb)
        h, w       = frame_bgr.shape[:2]
        results    = []
        masks_kept = []   # alignés sur `results` (marquages) — pour l'arbitrage entre prompts

        # Une seule boucle « une image, plusieurs prompts » (brique commune) : l'image encodée une
        # fois pour toutes les lignes sous ⚑ sam3_shared_encoding, sinon une fois par ligne.
        from wama.common.backends.sam3_processor import segment_prompts
        lines = self._lines()
        outputs = segment_prompts(self._processor, pil_frame, self._texts(),
                                  shared_image=self.shared_image)

        # ── Road markings ──────────────────────────────────────────────────
        for pd, output in zip(lines, outputs):
            label  = pd.get('label', 'marking')
            prompt = pd['prompt'].strip()
            if output is None:
                logger.debug(f"[SAM3RoadAnalyzer] prompt '{label}' failed")
                continue

            masks  = _as_seq(output.get('masks'))
            scores = _as_seq(output.get('scores'))

            # Diagnostic : ce que SAM3 renvoie au seuil de CET appel (la librairie trie avant de
            # rendre — jusqu'au 2026-10-16 elle coupait à 0,5 quel que soit le seuil demandé).
            # Avec un seuil bas, il distingue « rien détecté » de « détecté mais score faible ».
            if len(masks):
                logger.info("[SAM3] '%s' : %d mask(s), scores=%s (seuil %.2f)",
                            label, len(masks),
                            [round(float(s), 3) for s in scores[:6]], thr)

            for i, mask in enumerate(masks):
                score = float(scores[i]) if i < len(scores) else 1.0
                if score < thr:
                    continue
                mask_np = _to_numpy(mask, (h, w))
                bbox    = _mask_to_bbox(mask_np)
                polygon = _mask_to_polygon(mask_np)   # nécessaire à l'auto-calibration (coins passage)
                results.append({
                    'type':       'sam3_marking',
                    'label':      label,
                    'prompt':     prompt,
                    'bbox':       bbox,
                    'polygon':    polygon,
                    'confidence': round(score, 3),
                    # Required fields for the main detections loop in tasks.py
                    'class_name': label,
                    'track_id':   None,
                    'proximity':  0.0,
                })
                masks_kept.append(mask_np > 127)

        if self.arbitrate and len(lines) > 1 and len(results) > 1:
            results, dropped = arbitrate_labels(results, masks_kept)
            for k, n in dropped.items():
                self.arbitrated[k] = self.arbitrated.get(k, 0) + n

        # ── Road mask fallback ─────────────────────────────────────────────
        if self.road_fallback:
            try:
                output = outputs[len(lines)]
                if output is None:
                    raise RuntimeError('road prompt failed')
                masks  = _as_seq(output.get('masks'))
                scores = _as_seq(output.get('scores'))
                for i, mask in enumerate(masks):
                    score = float(scores[i]) if i < len(scores) else 1.0
                    if score < thr:
                        continue
                    mask_np = _to_numpy(mask, (h, w))
                    polygon = _mask_to_polygon(mask_np)
                    if not polygon:
                        continue
                    results.append({
                        'type':       'road_mask',
                        'class_name': 'drivable area (sam3)',
                        'polygon':    polygon,
                        'confidence': round(score, 3),
                    })
                    break  # one road mask per frame is enough
            except Exception as e:
                logger.debug(f"[SAM3RoadAnalyzer] road fallback failed: {e}")

        return results
