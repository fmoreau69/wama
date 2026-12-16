import os
import gc
import cv2
import numpy as np

from pathlib import Path

from .detection_base import DetectionBackend

# `torch` et `ultralytics` s'importent À L'USAGE (2026-12-16, accord de Fabien) : ce module est
# chargé avec les URL (vues → tâches de l'Anonymizer), donc par la PREMIÈRE requête de chaque worker
# web, et `ultralytics` y tirait SAM 3, torchvision et torch._dynamo — mesuré ~85 s, payées par
# l'utilisateur qui ouvrait la première page après une relance. Seule la tâche de détection les lit.

#: Détections gardées par image. Le défaut d'ultralytics (300) TRONQUAIT une foule en silence :
#: sur « le plus grand selfie du monde » (2026-10-10), le détecteur de visages s'arrêtait net à
#: 300 boîtes et les autres visages restaient nets. Anonymiser ne plafonne pas.
MAX_DETECTIONS = 5000
#: Côté minimal où une IMAGE est AUSSI analysée : une petite image (580 px) noie les visages
#: lointains sous la résolution du détecteur. Mesuré sur le même selfie : 307 visages à 580 px,
#: 517 à 1280, 531 à 1920. Mais l'agrandissement PERD des visages flous (Faces_01 : les deux
#: passants du fond, trouvés à 640, perdus à 1280) — d'où les deux échelles réunies, jamais une
#: seule. Une image coûte peu ; la vidéo garde sa taille (une passe par frame).
IMAGE_MIN_INFERENCE_SIZE = 1280


class Anonymize(DetectionBackend):
    def __init__(self, source_dir=None, destination_dir=None):
        import torch
        from ultralytics import settings
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        print(f"Using device: {self.device}")

        self.source, self.destination = self.working_dirs(source_dir, destination_dir)
        self.input_path, self.output_path = None, None
        self.save_path, self.models_dir = './runs', './models'
        settings.update({'runs_dir': self.save_path, 'weights_dir': self.models_dir})

        # Model settings
        self.class_list = []
        self.classes2blur = ['face', 'plate']  # ['person', 'car', 'truck', 'bus']
        self.model_name = None
        self.model_path = None
        self.model = None
        self.device = None
        self.tracker = None
        self.usage = (('predict', 'track'), ('detect', 'segment'))
        self.mode = self.usage[0][1]
        self.task = self.usage[1][0]
        self.meta_data = None
        self.ret_mask = False
        self.vid_writer = None
        self.results = None
        self.plotted_img = None

        # ── MULTI-MODÈLES (2026-08-13) ────────────────────────────────────────────────────
        # `self.models` : un descripteur par modèle chargé — {'yolo', 'path', 'name',
        # 'classes' (celles qu'il doit couvrir), 'seg' (segmentation ?), 'indices'}.
        # `self.model` reste le PREMIER : tout le code historique (is_loaded, suffixe de
        # sortie, gardes) continue de fonctionner sans le savoir.
        #
        # POURQUOI ICI ET PAS DANS UN SECOND PIPELINE. Le chemin multi-modèles vivait dans
        # `detection_only.py` + `merged_blur.py` + un transport Redis : une réimplémentation
        # qui avait PERDU l'interpolation, le format de sortie, le statut RUNNING, l'ETA et
        # l'annulation, et qui décodait la vidéo N+1 fois. Tout cela existe déjà, correct,
        # dans cette classe. Lui apprendre N modèles coûte moins que maintenir deux chaînes,
        # et récupère ces cinq fonctions d'un coup.
        self.models = []
        self._resultats_par_modele = []

        # Option settings
        self.blur_ratio = 25
        self.rounded_edges = 5
        self.progressive_blur = 15
        self.ROI_enlargement = 1.05
        self.conf = 0.25
        self.blur = True
        self.show = True
        self.line_width = None
        self.boxes = True
        self.show_labels = True
        self.show_conf = True
        self.save = False
        self.save_txt = False

        # Interpolation settings
        self.interpolate_detections = True
        self.max_interpolation_frames = 15  # Will be capped at 0.5s based on FPS
        self.detection_buffer = {}  # {track_id: [(frame_idx, bbox, label), ...]}

    # ── Contrat commun (BaseModelBackend) ────────────────────────────────────
    # Dépendances et empreinte VRAM déclaratives : c'est ce que le gouverneur réserve si la
    # mesure autour du chargement n'est pas concluante. YOLOv8n ≈ 0,5 Go, yolov8m ≈ 2 Go.
    #: Moteur piloté (contrat commun). ⚠ Déclaré le 2026-09-06 : cette classe vit HORS
    #: du paquet `backends/`, donc le registre ne la voit pas et l'invariant « tout
    #: backend concret déclare ENGINE » ne pouvait pas la rattraper — angle mort mesuré
    #: ce jour. La déclaration est posée MAINTENANT pour que le déplacement à venir
    #: n'ait plus qu'à déplacer.
    ENGINE = 'ultralytics'
    REQUIRED_PACKAGES = ['ultralytics']
    recommended_vram_gb = 2

    @property
    def is_loaded(self) -> bool:
        return self.model is not None

    def unload(self) -> None:
        """Libère LES modèles YOLO (et la réservation VRAM, via l'enveloppe du contrat commun)."""
        if self.model is None and not self.models:
            return
        self.model = None
        # En multi-modèles, oublier `self.model` seul laisserait les autres poids en VRAM :
        # c'est la fuite que le gouverneur de ressources ne saurait pas reprendre.
        self.models = []
        self._resultats_par_modele = []
        try:
            import gc
            import torch
            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:
            pass

    # `load_model(**kwargs)` (nom historique, hérité de DetectionBackend) délègue ICI : c'est
    # ce qui fait passer tous les appelants par la déclaration d'empreinte.
    def load(self, **kwargs) -> bool:
        """
        Charge UN modèle (`model_path=`) ou PLUSIEURS (`models=[{'path','classes'}, …]`).

        `models` prime quand il est fourni. Chaque descripteur porte les classes que CE modèle
        doit couvrir : c'est la couverture (`couvrir_classes`) qui les a réparties, la classe ne
        redécide rien. Le premier modèle devient `self.model` — le reste du code historique le
        voit comme avant.
        """
        descripteurs = kwargs.get('models') or []
        if not descripteurs:
            self.model_name = 'yolov8n-seg.pt' if self.task == 'segment' else "yolov8n.pt"
            if any([classe in self.classes2blur for classe in ['face', 'plate']]):
                self.model_name = "yolov8m_faces&plates_720p.pt"
            chemin = kwargs.get('model_path', os.path.join(self.models_dir, self.model_name))
            descripteurs = [{'path': chemin, 'classes': None}]
            if 'model_path' not in kwargs:
                # Chemin par défaut : on conserve le `model_name` calculé ci-dessus.
                descripteurs[0]['name'] = self.model_name

        self.models = []
        for d in descripteurs:
            chemin = d.get('path') or d.get('model_path')
            if not chemin:
                continue
            print(f'Model used: {chemin}')
            if str(chemin).lower().endswith('.onnx'):
                # ultralytics crée SA session onnxruntime : sans le préchargement des
                # bibliothèques CUDA, elle tourne sur le processeur (2026-11-26, banc des plaques).
                from wama.common.utils.onnx_utils import preload_cuda_libraries
                preload_cuda_libraries()
            from ultralytics import YOLO
            y = YOLO(chemin)
            classes_modele = list(y.model.names.values()) if hasattr(y.model, 'names') \
                else list((getattr(y, 'names', {}) or {}).values())
            self.models.append({
                'yolo': y,
                'path': chemin,
                'name': d.get('name') or os.path.basename(chemin),
                # Classes que ce modèle doit couvrir. None = « toutes celles qu'il connaît »,
                # comportement historique du mono-modèle.
                'classes': [c.lower() for c in (d.get('classes') or [])] or None,
                'seg': self._est_segmentation(chemin, y),
                'class_list': classes_modele,
            })

        if not self.models:
            print('❌ Aucun modèle chargeable')
            return False

        premier = self.models[0]
        self.model = premier['yolo']
        self.model_path = premier['path']
        self.model_name = premier['name']
        self.class_list = premier['class_list']

        # ── EMPREINTE VRAM DÉCLARÉE AU GOUVERNEUR (multi-modèles) ────────────────────────
        # `_wrap_load` (common/backends/base.py) MESURE la VRAM prise autour de ce `load()` et
        # ne retombe sur `recommended_vram_gb` que si la mesure est nulle. Or `YOLO(chemin)` ne
        # place RIEN sur le GPU — le device n'arrive qu'au `track()`/`predict()`. La mesure vaut
        # donc ~0 et c'est bien la valeur déclarée qui est réservée. Sans mise à l'échelle, on
        # annoncerait 1 modèle alors qu'on en charge N, et le gouverneur laisserait un autre
        # process prendre la place manquante.
        # Attribut d'INSTANCE, pas une `property` : `backends/manager.py:68` lit
        # `recommended_vram_gb` sur la CLASSE, où une property rendrait l'objet property.
        base_gb = type(self).recommended_vram_gb or 0
        if base_gb:
            self.recommended_vram_gb = base_gb * len(self.models)

        # `task`/`ret_mask` sont GLOBAUX à l'appel ultralytics : dès qu'UN modèle segmente, on
        # demande les masques. Chaque modèle reste interrogé selon SON propre drapeau `seg`
        # au moment de lire les résultats — un détecteur ne rendra simplement pas de masques.
        self._is_segmentation_model = premier['seg']
        if any(m['seg'] for m in self.models):
            self.task = 'segment'
            self.ret_mask = True
            print(f'[Segmentation] {sum(1 for m in self.models if m["seg"])} modèle(s) de '
                  f'segmentation → task={self.task}')
        return True

    def _reessayer(self, operation, replier_sur_cpu=None):
        """Exécute `operation` avec récupération VRAM (brique `MemoryManager`), ou tel quel si
        le model_manager est indisponible — une dépendance de confort ne doit pas empêcher de
        flouter."""
        try:
            from wama.model_manager.services.memory_manager import MemoryManager
        except Exception:
            return operation()
        return MemoryManager.reessayer_apres_liberation(
            operation, proprietaire='anonymizer', replier_sur_cpu=replier_sur_cpu)

    @staticmethod
    def _indices_classes(class_list, voulues) -> list:
        """
        Index des classes du modèle correspondant à `voulues`, **alias compris**.

        Indispensable : `couvrir_classes` rend les classes dans le vocabulaire de l'APPELANT
        (`plate`), et le modèle peut les nommer autrement (`license_plate`). Comparer les
        libellés bruts ferait rendre une liste vide, et le modèle serait écarté sans un mot.
        """
        from wama.common.services.model_coverage import (
            formes_equivalentes, normaliser_classe,
        )
        acceptees = set()
        for v in (voulues or []):
            acceptees |= formes_equivalentes(v)
        return [i for i, nom in enumerate(class_list)
                if normaliser_classe(nom) in acceptees]

    def _est_segmentation(self, chemin: str, y) -> bool:
        """Ce modèle-ci segmente-t-il ? (variante par modèle de `_detect_segmentation_model`)."""
        bas = (chemin or '').lower()
        if 'seg' in bas or '/segment/' in bas or '\\segment\\' in bas:
            return True
        try:
            return getattr(y, 'task', None) == 'segment'
        except Exception:
            return False

    def _detect_segmentation_model(self):
        """
        Detect if the loaded model is a segmentation model.

        Returns:
            bool: True if model supports segmentation, False otherwise
        """
        if not self.model:
            return False

        # Check if model path contains 'seg' or is in segment directory
        if 'seg' in self.model_path.lower() or '/segment/' in self.model_path or '\\segment\\' in self.model_path:
            return True

        # Check model task
        try:
            if hasattr(self.model, 'task') and self.model.task == 'segment':
                return True
        except:
            pass

        return False

    def _get_model_suffix(self):
        """
        Get a short model identifier for output filename.

        Returns:
            str: Model suffix (e.g., 'yolov8m', 'yolov8n-seg')
        """
        # Multi-modèles : le nom d'UN modèle mentirait sur le contenu du fichier produit.
        # Même suffixe que l'ancien chemin (`_blurred_multi-model`) : les sorties déjà sur disque
        # gardent un nom cohérent avec les nouvelles.
        if len(self.models) > 1:
            return 'multi-model'
        if not self.model_name:
            return 'yolo'

        # Extract model name without extension
        name = os.path.splitext(self.model_name)[0]

        # Simplify common patterns
        if 'faces&plates' in name.lower():
            # e.g., "yolov8m_faces&plates_720p" -> "yolov8m-fp"
            if 'yolov8m' in name.lower():
                return 'yolov8m-fp'
            elif 'yolov8l' in name.lower():
                return 'yolov8l-fp'
            elif 'yolov8x' in name.lower():
                return 'yolov8x-fp'
            return 'yolo-fp'

        # For standard YOLO models, keep it simple
        # e.g., "yolov8n-seg" -> "yolov8n-seg", "yolov8m" -> "yolov8m"
        return name.lower()

    def detect(self, **kwargs) -> dict:
        """Le process « DÉTECTION » (2026-10-04) : les objets des classes demandées, frame par
        frame, TOUS MODÈLES RÉUNIS — rendus en document `detections` (`common/utils/detections`),
        que le process « Floutage » relit. Rien n'est flouté, rien n'est écrit ici.

        Une passe par modèle sur la même source, en FLUX (`stream=True`) : aucune frame n'est
        gardée en mémoire — l'ancienne passe unique gardait la vidéo entière pour la flouter
        ensuite. Chaque modèle ne détecte QUE les classes qui lui ont été confiées, selon SON
        vocabulaire (les index de classe diffèrent d'un jeu de poids à l'autre).

        kwargs : `media_path`, `classes2blur`, `detection_threshold`, `on_frame(i, image,
        détections)` (aperçu « pendant », limité par la tâche), `progress(faites, total)`,
        `kept` (les plages gardées de la card — seules leurs images sont analysées).
        """
        from wama.common.utils import detections as dets
        from wama.common.utils.video_utils import is_image
        if not self.models:
            raise RuntimeError("Aucun modèle de détection chargé.")
        source = kwargs.get('media_path') or self.input_path
        self.input_path = source
        self.classes2blur = kwargs.get('classes2blur', self.classes2blur)
        wanted = [c.lower() for c in self.classes2blur]
        threshold = float(kwargs.get('detection_threshold', self.conf))
        on_frame, progress = kwargs.get('on_frame'), kwargs.get('progress')

        image_mode = is_image(source)
        if image_mode:
            image = cv2.imread(source)
            if image is None:
                raise RuntimeError(f"Image illisible : {os.path.basename(source)}")
            height, width = image.shape[:2]
            fps, total = 0.0, 1
        else:
            capture = cv2.VideoCapture(source)
            fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
            width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
            capture.release()

        doc = dets.new_document(
            media='image' if image_mode else 'video', width=width, height=height, fps=fps,
            frame_count=total, engine='yolo', models=[m['name'] for m in self.models],
            classes=wanted)
        doc['tag'] = self._get_model_suffix()
        # Le PLANCHER réellement demandé (2026-11-25) : sous lui, rien n'a été gardé.
        doc['conf_floor'] = round(threshold, 3)
        # La DÉCIMATION de la card (`DetectionBackend.decimation_for`, 2026-11-19) : ultralytics
        # analyse une image sur `step` (`vid_stride`), le suivi reste sur les images analysées ; le
        # document le dit, le floutage déduit les autres. YOLO n'en déclare aucune par défaut.
        step = 1 if image_mode else self.decimation_for(**{**kwargs, 'fps': fps})
        if step > 1:
            doc['decimation'] = step
        # La COUPE de la card (`kept`, `ROUTE §10.7.14 ⑱`) : seules les images des plages gardées
        # sont analysées, à leur rang dans la source ; le document le dit.
        kept = None if image_mode else kwargs.get('kept')
        if kept:
            doc['kept'] = [list(span) for span in kept]

        passes = []
        for rang, entree in enumerate(self.models):
            voulues = entree['classes'] or wanted
            indices = self._indices_classes(entree['class_list'], voulues)
            if not indices:
                print(f"[Detection] {entree['name']} : aucune classe demandée en commun "
                      f"({voulues}) — modèle ignoré pour ce média")
                continue
            entree['indices'] = indices
            passes.append((rang, entree, indices))

        for n, (rang, entree, indices) in enumerate(passes):
            def _results(dev, _e=entree, _idx=indices):
                """`(rang dans la source, résultat)` de chaque image analysée."""
                if image_mode:
                    # Une image passe à ses DEUX échelles, réunies (frame 0 pour chacune) : la
                    # taille native garde les visages flous que l'agrandissement perd, l'échelle
                    # agrandie trouve les visages minuscules d'une foule (cf. `IMAGE_MIN_…`).
                    native = max(image.shape[:2])
                    return [(0, r) for size in sorted({native, max(native, IMAGE_MIN_INFERENCE_SIZE)})
                            for r in _e['yolo'].predict(
                                source=image, task=self.task, device=dev,
                                retina_masks=self.ret_mask, imgsz=size, conf=threshold,
                                classes=_idx, max_det=MAX_DETECTIONS, verbose=False)]
                if kept:
                    return self._kept_results(_e, _idx, dev, source, step, kept, width, threshold)
                # Une vidéo : chaque image analysée, SANS suivi (2026-11-26, `ROADMAP §17quater` 2c).
                # `track()` ne rendait que les boîtes associées par son traceur — un objet nouveau
                # sous 0,25 et toute boîte sous 0,1 disparaissaient (`ultralytics/trackers/
                # track.py:93-97`) ; le suivi se fait après, sur l'union des détecteurs
                # (`detection_tracking.track_document`), sans rien retirer.
                return ((index * step, r) for index, r in enumerate(_e['yolo'].predict(
                    source=source, task=self.task, device=dev, retina_masks=self.ret_mask,
                    imgsz=width, classes=_idx, conf=threshold, max_det=MAX_DETECTIONS,
                    stream=True, verbose=False, vid_stride=step)))

            def _pass(dev, _rang=rang, _e=entree, _n=n):
                # Collectées À PART puis réunies au document : une passe REJOUÉE après une
                # erreur CUDA (`_reessayer`) n'ajoute pas deux fois ses détections.
                local = []
                for index, result in _results(dev):
                    found = list(self._frame_detections(_rang, _e, result, wanted, threshold))
                    if found:
                        local.append((index, found))
                    if on_frame:
                        earlier = doc.get('_index', {}).get(index)
                        shown = (doc['frames'][earlier]['d'] if earlier is not None else []) + found
                        on_frame(index, result.orig_img, shown)
                    if progress:
                        done = _n * max(total, 1) + index + 1
                        progress(done, len(passes) * max(total, 1))
                return local

            # Repli CPU sur une IMAGE seulement (quelques secondes) ; sur une vidéo il durerait
            # des heures et donnerait l'illusion d'un blocage — l'échec remonte, dit.
            found_frames = self._reessayer(
                lambda: _pass(self.device),
                replier_sur_cpu=(lambda: _pass('cpu')) if image_mode else None)
            for index, found in found_frames:
                dets.add(doc, index, found)
        print(f"[Detection] {dets.count(doc)} détection(s) sur {len(doc['frames'])} frame(s)")
        return doc

    #: Les images d'une vidéo COUPÉE passent à ultralytics par paquets de ce nombre : il ne lit en
    #: flux qu'un fichier entier, une liste d'images d'un bloc (`ultralytics/data/build.check_source`).
    KEPT_CHUNK = 16

    def _kept_results(self, entry, indices, device, source, step, kept, width, threshold):
        """`(rang dans la source, résultat)` des images GARDÉES d'une vidéo coupée — lues par la
        brique commune (`media_cut.kept_frames` : la décimation et la coupe), analysées par
        paquets avec les réglages du flux entier."""
        from itertools import chain

        from wama.common.utils.media_cut import kept_frames
        capture = cv2.VideoCapture(source)
        try:
            ranks, images = [], []
            for rank, image in chain(kept_frames(capture, kept, step), [(None, None)]):
                if rank is not None:
                    ranks.append(rank)
                    images.append(image)
                if images and (rank is None or len(images) >= self.KEPT_CHUNK):
                    results = entry['yolo'].predict(
                        source=images, task=self.task, device=device, retina_masks=self.ret_mask,
                        imgsz=width, classes=indices, conf=threshold, max_det=MAX_DETECTIONS,
                        verbose=False)
                    yield from zip(ranks, results)
                    ranks, images = [], []
        finally:
            capture.release()

    def _frame_detections(self, rang, entree, result, classes, threshold):
        """Détections de CE modèle sur CETTE frame, au format du document : classe demandée
        (alias compris — le modèle rend `License_Plate` là où la demande dit `plate`), au-dessus
        du seuil ; contour en polygones quand le modèle segmente ; piste préfixée du rang du
        modèle (deux modèles numérotent leurs pistes indépendamment : sans préfixe, la piste 1
        des visages et la piste 1 des plaques se confondraient à l'interpolation)."""
        from wama.common.services.model_coverage import formes_equivalentes, normaliser_classe
        from wama.common.utils import detections as dets
        if not result.boxes:
            return
        acceptees = set()
        for v in (entree.get('classes') or classes or []):
            acceptees |= formes_equivalentes(v)
        # Le MASQUE lui-même, jamais `masks.xy` : ultralytics y relie par un trait les morceaux d'une même forme
        # (`merge_multi_segment`), et ce trait se floutait — des traînées sur les façades (2026-12-04).
        masks = None
        if entree.get('seg') and getattr(result, 'masks', None) is not None:
            masks = result.masks.data
        for i, d in enumerate(result.boxes):
            label = result.names[int(d.cls)]
            confidence = float(d.conf)
            if normaliser_classe(label) not in acceptees or confidence < threshold:
                continue
            polygons, box = None, d.xyxy[0].cpu().numpy().tolist()
            # Un masque qui n'est pas à la taille de l'image (`retina_masks`) ne se pose pas dessus : le rectangle.
            if masks is not None and i < len(masks) and tuple(masks[i].shape) == tuple(result.orig_shape):
                # Dans la boîte seulement : le masque est nul au-dehors (`process_mask_native` l'y rogne), et lire
                # l'image entière pour chaque objet coûtait cinq fois plus (une foule).
                height, width = masks[i].shape
                x0, y0 = max(0, int(box[0]) - 2), max(0, int(box[1]) - 2)
                mask = masks[i][y0:min(height, int(box[3]) + 3), x0:min(width, int(box[2]) + 3)]
                polygons = dets.mask_to_polygons(mask.cpu().numpy(), offset=(x0, y0)) or None
            raw = getattr(d, 'id', None)
            track = f"m{rang}:{int(raw)}" if raw is not None else None
            yield dets.detection(box=box, label=label,
                                 conf=confidence, track=track, polygons=polygons)


def stop_process():
    print('Process stopped')
