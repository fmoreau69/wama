"""
Django models for Cam Analyzer.
"""
import os
import uuid
from pathlib import Path

from django.conf import settings
from django.db import models


def get_unique_filename(directory: str, filename: str) -> str:
    """Generate a unique filename, adding UUID suffix only if needed."""
    Path(directory).mkdir(parents=True, exist_ok=True)
    target_path = os.path.join(directory, filename)
    if not os.path.exists(target_path):
        return filename
    name, ext = os.path.splitext(filename)
    return f"{name}_{uuid.uuid4().hex[:8]}{ext}"


def _default_analyzed_positions():
    """Caméras analysées par YOLO (détection d'objets) par défaut. Les 4 vues sont
    traitées → fondation du tracking 360° (trajectoires continues d'une vue à
    l'autre). NB : yolopv2/road_segmenter restent front-only (calibration =
    Phase C ; côtés à calibrer via marquages de voie, cf. Roadmap) ; SAM3 a ses propres
    caméras, `_default_sam3_positions`."""
    return ['front', 'rear', 'left', 'right']


def _default_sam3_positions():
    """Caméras où SAM3 cherche les marquages : l'avant seul par défaut (source de la calibration
    par les passages piétons et du recalage ortho)."""
    return ['front']


def _default_anonymize_classes():
    """Ce qu'une vidéo de caméra embarquée montre d'identifiant : visages et plaques."""
    return ['face', 'plate']


def cam_upload_path(instance, filename):
    """Dossier d'entrée du cam_analyzer — par la BRIQUE COMMUNE `app_media_dir`.

    ⚠ Ce site composait `cam_analyzer/<user_id>/input` À LA MAIN jusqu'au 2026-09-12 : c'était
    le **62ᵉ littéral**, celui que le portage des 61 n'a pas vu. Deux raisons, et les deux sont
    des leçons :
      1. il vit dans `wama_lab/`, hors du périmètre balayé — *une garde qui liste ses fichiers
         ne protège que les mondes qu'on a pensé à y mettre* ;
      2. il n'emploie pas l'idiome cherché (`f'app/{user_id}/input'`) mais `os.path.join`, que
         le motif de la garde ne reconnaît pas.

    Il aurait été le seul à écrire encore dans l'ancien arbre APRÈS la bascule — ses fichiers
    déjà déposés déplacés, les suivants non : une app coupée en deux, sans une erreur. Trouvé
    parce que la nouvelle garde raisonne par CHAMP au lieu de chercher des chaînes.

    ⚠ `user_id = 0` quand la session n'a pas d'utilisateur : comportement HISTORIQUE conservé,
    et volontairement pas « corrigé » ici — changer la destination d'un fichier orphelin est un
    autre sujet que changer la forme du chemin.
    """
    from wama.common.utils.media_paths import app_media_dir

    user_id = instance.session.user.id if instance.session and instance.session.user else 0
    relative_dir = app_media_dir('cam_analyzer', user_id, 'input')
    full_dir = os.path.join(settings.MEDIA_ROOT, relative_dir)
    unique_filename = get_unique_filename(full_dir, filename)
    return f"{relative_dir}/{unique_filename}"


class AnalysisProfile(models.Model):
    """Reusable analysis configuration (YOLO model, target classes, thresholds)."""

    TASK_CHOICES = [
        ('detect', 'Detection'),
        ('segment', 'Segmentation'),
    ]

    REPORT_TYPE_CHOICES = [
        ('proximity_overtaking', 'Proximité & Dépassements'),
        ('intersection_insertion', 'Insertions aux intersections'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='cam_analysis_profiles'
    )
    name = models.CharField(max_length=100)
    intersections = models.JSONField(
        default=list,
        blank=True,
        help_text=(
            "Liste de {name, lat, lon, radius_m, interest_radius_m?}. "
            "DEUX rayons DÉCORRÉLÉS (2026-07-29) : "
            "`radius_m` = rayon d'ANALYSE, il ne borne que le traitement à venir "
            "(YOLO/SAM…) et ne sert qu'à économiser du temps de calcul quand l'analyse "
            "n'a pas encore eu lieu — le changer n'invalide aucune donnée existante. "
            "`interest_radius_m` = rayon d'INTÉRÊT du rapport, il filtre les interactions "
            "retenues et se dérive des détections déjà en base, donc il se change SANS "
            "recalcul et peut dépasser le rayon d'analyse. Absent → retombe sur `radius_m`. "
            "Résolution : `intersection_analyzer.interest_radius_m()`."
        ),
    )
    road_model_path = models.CharField(
        max_length=500,
        blank=True,
        help_text='Optional YOLO segmentation model (.pt) for road/drivable-area detection',
    )
    report_type = models.CharField(
        max_length=30,
        choices=REPORT_TYPE_CHOICES,
        default='proximity_overtaking',
    )
    model_path = models.CharField(max_length=500)
    task_type = models.CharField(max_length=10, choices=TASK_CHOICES, default='detect')
    target_classes = models.JSONField(default=list)
    confidence = models.FloatField(default=0.25)
    iou_threshold = models.FloatField(default=0.45)
    tracker = models.CharField(max_length=50, default='botsort')
    # ── SAM3 road markings (Phase Avancée) ───────────────────────────────────
    sam3_markings_enabled = models.BooleanField(
        default=False,
        help_text='Enable SAM3 detection of road markings (stop lines, crossings) in intersection windows',
    )
    sam3_markings_prompts = models.JSONField(
        default=list,
        blank=True,
        help_text='List of {label, prompt} dicts for SAM3 road marking detection',
    )
    sam3_as_road_fallback = models.BooleanField(
        default=False,
        help_text='Use SAM3 to generate road_mask entries when road_model_path is absent',
    )
    # Caméras où SAM3 cherche les marquages (2026-12-19, demande de Fabien : mesurer l'erreur de la
    # caméra droite sur des marquages normés). Les marquages d'une autre caméra que l'avant ne
    # servent que de CONTRÔLE : ni l'auto-calibration par les passages piétons ni l'agrégation monde
    # (recalage ortho) ne les lisent (`pass_tracking.SAM3_CALIBRATION_POSITION`) — une caméra ne se
    # calibre pas sur ce qui la contrôle.
    # Non surveillé par la passe : ajouter une caméra ne périme pas celles déjà faites.
    sam3_positions = models.JSONField(
        default=_default_sam3_positions,
        db_default=models.Value(['front'], output_field=models.JSONField()),
        blank=True,
        help_text="Caméras où SAM3 cherche les marquages (défaut : l'avant seul).",
    )
    sam3_fps = models.FloatField(
        default=2.0,
        help_text='Cadence cible SAM3 (images segmentées/s) — l\'affichage interpole '
                  'entre les keyframes, densifier n\'est utile qu\'en dernier recours',
    )
    # 2026-12-24 (proposition de Fabien : « laisser 2 i/s au profil, mais ajouter une option 12 i/s pour les
    # passages d'intérêt ») : la cadence là où un passage piéton de l'orthophoto est dans le champ de la
    # caméra (`ortho_markings.crossing_view_spans`) — ce qui sert à l'auto-calibration. 0 = la même partout.
    sam3_crossing_fps = models.FloatField(
        default=0.0, db_default=0.0,
        help_text='Cadence SAM3 (images/s) là où un passage piéton de la carte est en vue — 12 = toutes '
                  'les images ; 0 = la cadence générale',
    )
    restrict_to_intersection_windows = models.BooleanField(
        default=True,
        help_text='Skip YOLO inference outside intersection windows (intersection_insertion only)',
    )
    # ── Anonymisation pour l'AFFICHAGE (2026-10-12) ─────────────────────────────────────────
    # Passes `anonymize_detect` / `anonymize_blur` : les vidéos floutées ne servent qu'à être
    # MONTRÉES (démonstration publique) — l'analyse lit toujours les vidéos d'origine. Les
    # détecteurs sont ceux que l'Anonymizer choisit pour ces classes à ce cran du curseur.
    anonymize_classes = models.JSONField(
        default=_default_anonymize_classes,
        db_default=models.Value(['face', 'plate'], output_field=models.JSONField()),
        blank=True,
        help_text="Classes floutées dans les vidéos d'affichage (vocabulaire de l'Anonymizer).",
    )
    anonymize_quality = models.PositiveSmallIntegerField(
        default=50, db_default=50,
        help_text="Curseur rapide/qualité de l'Anonymizer (0 = rapide, 100 = précis) pour les "
                  "vidéos d'affichage.",
    )
    # Seuil du FLOUTAGE (2026-10-26) : le détecteur de plaques garde son propre seuil (0,10) et
    # ignore celui de la détection — sur des vidéos de 384×248 il voit des plaques dans les
    # zébras et les reflets, et l'interpolation en fait des bandes floutées. Le filtre est posé
    # au floutage : le changer ne refait que la passe `anonymize_blur` (CPU), pas la détection.
    # 0,25 = le `detection_threshold` déclaré par défaut au schéma de l'Anonymizer.
    anonymize_min_confidence = models.FloatField(
        default=0.25, db_default=0.25,
        help_text="Confiance minimale d'une détection pour être floutée dans les vidéos "
                  "d'affichage (passe de floutage seule, sans nouvelle détection) — le seuil des "
                  "classes qui n'ont pas le leur.",
    )
    # Un seuil PAR CLASSE (2026-10-28, demande de Fabien) : une plaque oubliée et un visage oublié
    # n'ont pas le même coût, et les fausses détections viennent des plaques — relever leur seuil
    # ne doit pas toucher aux visages. Même passe de floutage, même coût : le filtre porte sur la
    # liste des détections, la vidéo n'est réécrite qu'une fois.
    anonymize_class_min_confidence = models.JSONField(
        default=dict, db_default=models.Value({}, output_field=models.JSONField()), blank=True,
        help_text="Seuil de floutage propre à une classe ({classe: confiance}, vocabulaire de "
                  "`anonymize_classes`) ; une classe absente prend `anonymize_min_confidence`.",
    )
    analyzed_positions = models.JSONField(
        default=_default_analyzed_positions,
        blank=True,
        help_text='Camera positions to run YOLO on (default: front+rear). Others are extracted as MP4 for visualisation only.',
    )
    # ── Géométrie & calibration (Phase 3b — distance homographique) ──────────
    # Voir CAM_ANALYZER_DISTANCE_DESIGN.md. Toutes les valeurs sont des a priori
    # surchargeables par l'utilisateur (idéalement mesurées, sinon normes FR /
    # constructeur). L'homographie estimée depuis les lignes absorbe intrinsèques
    # + extrinsèques : ces champs servent d'a priori, de bornes et de fallback.
    geometry_enabled = models.BooleanField(
        default=False,
        help_text="Projeter les objets sur le plan-sol via homographie (distance/vitesse "
                  "géométriques). Off ou homographie non calculable → fallback pinhole (historique).",
    )
    yolopv2_all_views = models.BooleanField(
        default=False,
        help_text="Faire tourner yolopv2 (voies/route) sur les 4 vues (pour la calibration "
                  "360° des côtés) plutôt que sur la vue avant seule. OFF par défaut = analyse "
                  "plus légère/stable (yolopv2 front-only) ; ON = ~4× plus de segmentation.",
    )
    camera_calibration = models.JSONField(
        default=dict,
        blank=True,
        help_text="Calibration par position (tous champs optionnels) : {front:{lens_type,"
                  "fx_px,fy_px,cx_px,cy_px,distortion:[...],fov_h_deg,fov_v_deg,height_m,"
                  "pitch_deg,yaw_deg,roll_deg,mount_x_m,mount_y_m,homography:[[...]]}, ...}. "
                  "Manquants → estimés en ligne depuis les lignes, sinon pinhole.",
    )
    # Références sol métriques (normes FR par défaut)
    lane_width_m = models.FloatField(
        default=3.5,
        help_text="Largeur de voie (m) : échelle latérale de l'homographie ET corridor de "
                  "filtrage des véhicules stationnés.",
    )
    dash_mark_length_m = models.FloatField(
        default=3.0, help_text="Longueur d'un trait de ligne discontinue (m, T1 FR = 3).",
    )
    dash_gap_length_m = models.FloatField(
        default=9.0, help_text="Longueur d'un interstice de ligne discontinue (m, T1 FR = 9).",
    )
    crossing_band_width_m = models.FloatField(
        default=0.5, help_text="Largeur d'une bande de passage piéton (m, FR ≈ 0.5).",
    )
    crossing_gap_width_m = models.FloatField(
        default=0.5, help_text="Largeur entre bandes de passage piéton (m, FR ≈ 0.5).",
    )
    # Dimensions de la navette ego (placement en vue de dessus) — Navya Autonom par défaut
    ego_length_m = models.FloatField(default=4.75, help_text="Longueur navette ego (m).")
    ego_width_m = models.FloatField(default=2.11, help_text="Largeur navette ego (m).")
    ego_height_m = models.FloatField(default=2.65, help_text="Hauteur navette ego (m).")
    ego_cam_to_bumper_m = models.FloatField(
        null=True, blank=True,
        help_text="Distance approx. entre le bas du champ vidéo et le pare-choc (m), pour "
                  "caler l'origine des distances en vue de dessus. Approximation tolérée.",
    )
    # Fusion inertielle (accéléromètre RTMaps) pour l'ego-pose
    use_imu = models.BooleanField(
        default=True,
        help_text="Fusionner l'accélérométrie (si dispo) avec le GPS pour lisser trajectoire "
                  "et vitesse propre. Pas de cap (aucun gyroscope dans le flux).",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        unique_together = ['user', 'name']

    def __str__(self):
        return f"{self.name} ({self.task_type})"


class AnalysisSession(models.Model):
    """A multi-camera analysis session."""

    class Status(models.TextChoices):
        DRAFT = 'draft', 'Brouillon'
        PENDING = 'pending', 'En attente'
        PROCESSING = 'processing', 'En cours'
        COMPLETED = 'completed', 'Terminé'
        FAILED = 'failed', 'Échec'
        PAUSED = 'paused', 'En pause (annulé, données partielles)'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='cam_analysis_sessions'
    )
    name = models.CharField(max_length=200, blank=True)
    profile = models.ForeignKey(
        AnalysisProfile,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='sessions'
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT
    )
    source_type = models.CharField(
        max_length=10,
        default='video',
        help_text="'video' = individual camera files | 'rtmaps' = extracted from .rec",
    )
    gps_track = models.JSONField(
        default=list,
        blank=True,
        help_text='GPS telemetry: [{ts, lat, lon, speed_kmh, heading}, ...]',
    )
    gps_time_offset = models.FloatField(
        default=0.0,
        help_text="Décalage (secondes) à ajouter au temps VIDÉO pour retrouver le ts GPS "
                  "correspondant. Recalage manuel de la synchro GPS↔vidéo (appliqué à "
                  "l'affichage, sans ré-analyse). >0 = le GPS est en avance sur la vidéo.",
    )
    gps_time_scale = models.FloatField(
        default=1.0,
        help_text="Facteur d'échelle temps VIDÉO→temps réel : ts_gps = temps_vidéo*scale "
                  "+ offset. Corrige un fps AVI erroné (ex. AVI à 12fps mais capture réelle "
                  "12,5fps → scale≈0,96) → sinon la désync GRANDIT avec le temps. Calculé "
                  "auto depuis le .rec (video_timestamps).",
    )
    lane_width_m = models.FloatField(
        default=0.0,
        help_text="Largeur de voie (m) estimée AUTO depuis les marquages yolopv2 projetés "
                  "au sol (médiane de l'écartement latéral). 0 = non estimée (défaut UI 3,5m). "
                  "Sert de 1ère passe pour le gabarit de la vue de dessus ; slider = affinage.",
    )
    imu_track = models.JSONField(
        default=list,
        blank=True,
        help_text='Accéléromètre navette (RTMaps) : [{ts, ax, ay, az}, ...] en g. '
                  'Aucun gyroscope disponible dans le flux.',
    )
    intersection_windows = models.JSONField(
        default=list,
        blank=True,
        help_text='Pre-computed intersection traversals: [{name, lat, lon, radius_m, t_enter, t_exit, bearing_deg}, ...]',
    )
    config = models.JSONField(default=dict)
    results_summary = models.JSONField(default=dict, blank=True)
    progress = models.FloatField(default=0.0)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Analysis Session'
        verbose_name_plural = 'Analysis Sessions'

    def __str__(self):
        return f"{self.name or 'Session'} ({self.id})"

    @property
    def lane_events(self):
        """Les passages par voie de TOUTES les caméras de la session, dans l'ordre du temps — la
        source de la piste `lane_passes` (`apps.py`). Ils sont rangés par caméra (`LaneEvent`)."""
        return LaneEvent.objects.filter(camera__session=self).order_by('t_enter', 'camera_id', 'id')


class CameraView(models.Model):
    """A camera assigned to a position within a session."""

    class Position(models.TextChoices):
        FRONT = 'front', 'Avant'
        REAR = 'rear', 'Arrière'
        LEFT = 'left', 'Gauche'
        RIGHT = 'right', 'Droite'

    session = models.ForeignKey(
        AnalysisSession,
        on_delete=models.CASCADE,
        related_name='cameras'
    )
    position = models.CharField(max_length=10, choices=Position.choices)
    # ⚠ `max_length` EXPLICITE — le défaut Django est 100, et le pré-vol du déplacement vers le
    # domicile unique (`migrate_media_to_user_home --check`, 2026-09-12) mesure ici un chemin
    # cible de **103** caractères : c'est le SEUL champ fichier du dépôt que la bascule ferait
    # refuser par la base. C'est exactement la cause n°1 de l'échec du 2026-09-11, où le refus
    # était tombé à mi-parcours en laissant des lignes migrées et d'autres non.
    # 255 et non 106 : la marge ne se calcule pas sur le parc du jour. Les noms d'origine sont
    # PRÉSERVÉS (`output_naming._souche_utilisateur`), donc un titre de vidéo long suffit à
    # repousser la borne — et un varchar plus large ne coûte rien en Postgres.
    video_file = models.FileField(upload_to=cam_upload_path, max_length=500)
    label = models.CharField(max_length=100, blank=True)
    duration = models.FloatField(null=True, blank=True)
    fps = models.FloatField(null=True, blank=True)
    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    time_offset = models.FloatField(default=0.0)
    # Calibration sol PAR CAMÉRA (donc par session : les CameraView sont créées par
    # session). Remplace `AnalysisProfile.camera_calibration` (profil réutilisé entre
    # sessions → la calibration fuyait et devenait fausse au moindre décrochage caméra).
    # Format = entrée calib : {homography, source, rms_error_m, crossing:{width_m,length_m}}.
    ground_homography = models.JSONField(null=True, blank=True, default=None)

    class Meta:
        ordering = ['position']
        unique_together = ['session', 'position']

    def __str__(self):
        return f"{self.get_position_display()} - {self.label or os.path.basename(self.video_file.name)}"


class DetectionFrame(models.Model):
    """Frame-by-frame detection results (Phase 2)."""

    camera = models.ForeignKey(
        CameraView,
        on_delete=models.CASCADE,
        related_name='detections'
    )
    frame_number = models.IntegerField()
    timestamp = models.FloatField()
    detections = models.JSONField(default=list)
    processing_time_ms = models.FloatField(default=0.0)

    class Meta:
        ordering = ['camera', 'frame_number']
        unique_together = ['camera', 'frame_number']

    def __str__(self):
        return f"Frame {self.frame_number} - {self.camera}"


class DepthFrame(models.Model):
    """
    Étage 1 (ANALYSE) de la chaîne profondeur monoculaire : une carte de
    profondeur par frame échantillonnée, STOCKÉE sur disque (npz float16,
    long-côté sous-échantillonné) et référencée ici. BRUTE, à l'échelle du
    modèle qui l'a produite (`results_summary['depth_model']`) : l'étage 2
    ancre l'échelle d'un modèle non métrique (ZoeDepth, défaut depuis 2026-09-28).

    Découplage « analyse d'abord, calculs ensuite » : cette table est la donnée
    BRUTE ré-utilisable. Les calculs (plan de sol par RANSAC, cross-check
    distance) la relisent SANS ré-inférence GPU ; l'overlay de profondeur et
    les usages « véhicules stationnés / occlusion » s'en servent aussi.

    Granularité : une ligne par (camera, frame_number). La profondeur de
    contact par détection est écrite en plus dans DetectionFrame.detections
    (champ `depth_distance_m`), au plus près de chaque bbox.
    """

    camera = models.ForeignKey(
        CameraView,
        on_delete=models.CASCADE,
        related_name='depth_frames',
    )
    frame_number = models.IntegerField()
    timestamp = models.FloatField(default=0.0)
    # Focale estimée par le modèle (px) — repli ~0,8·W s'il n'en rend pas. La déprojection du
    # plan de sol prend depuis le 2026-09-28 les focales fx/fy du RIG, pas celle-ci.
    focal_px = models.FloatField(null=True, blank=True)
    # Chemin RELATIF à MEDIA_ROOT du .npz (clé 'depth' = carte float16 HxW, 'max_depth' = la borne sous
    # laquelle elle est écrite, absente avant le 2026-12-03 ; relue par `depth_estimator._load_depth_map`).
    # Sur disque, jamais en blob Postgres (cf. MEDIA_STORAGE_TIERING).
    depth_path = models.CharField(max_length=512)
    width = models.IntegerField(null=True, blank=True)
    height = models.IntegerField(null=True, blank=True)
    # Plage de la carte, dans SON unité, pour normaliser l'overlay sans relire le raster.
    d_min = models.FloatField(null=True, blank=True)
    d_max = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['camera', 'frame_number']
        unique_together = ['camera', 'frame_number']
        indexes = [models.Index(fields=['camera', 'frame_number'])]

    def __str__(self):
        return f"Depth {self.frame_number} - {self.camera}"

    @property
    def abs_path(self) -> str:
        return os.path.join(settings.MEDIA_ROOT, self.depth_path)


def depth_output_dir(camera) -> str:
    """Dossier disque des cartes de profondeur : `<domicile utilisateur>/depth/<session>/<position>/`.

    ⚠ Ce site FABRIQUAIT le chemin à la main (`cam_analyzer/<user_id>/depth/…`) et le portage
    des 61 sites vers `app_media_dir` du 2026-09-12 l'a MANQUÉ — c'est exactement le défaut que
    le docstring de cette brique décrit : *« chaque littéral oublié devient un dossier vide
    dans l'arbre, une preview morte ou un import qui écrit à l'ancien endroit — et rien ne le
    signale »*. Trouvé à la clôture du 12/09, **latent** : 0 `DepthFrame` en base (la passe est
    GPU, jamais lancée ici), donc rien n'avait encore été écrit au mauvais endroit.
    *Un littéral qui n'a jamais servi ne se signale pas — il attend le premier run.*
    """
    from wama.common.utils.media_paths import app_media_dir
    session = camera.session
    user_id = session.user.id if session and session.user else 0
    relative_dir = os.path.join(app_media_dir('cam_analyzer', user_id, 'depth'),
                                str(session.id), camera.position)
    Path(os.path.join(settings.MEDIA_ROOT, relative_dir)).mkdir(parents=True, exist_ok=True)
    return relative_dir


# Les PASSES d'une session n'ont plus de modèle propre depuis le 2026-10-04 : leur état est la
# ligne d'exécution COMMUNE (`common.ProcessRun`, une par passe × caméra), écrite et lue par
# `utils/pass_tracking.py` ; leurs libellés vivent dans son registre `PASSES`. L'ex-`AnalysisPass`
# en a été le modèle (ROUTE §10.6 4.1) — retiré en trois étapes, table sauvegardée avant sa
# suppression (CAM_ANALYZER_CHANGELOG, 2026-10-04).


class LaneEvent(models.Model):
    """
    Time span during which a tracked object stays in a single lane on a
    given camera. Emitted by the lane-events computer that scans
    DetectionFrames in chronological order and fires one event per
    (track_id, lane_id) span.

    intersection_window_idx links the event back to
    AnalysisSession.intersection_windows[idx] when it falls inside one
    (otherwise -1, meaning "outside any intersection").
    """

    camera = models.ForeignKey(
        CameraView,
        on_delete=models.CASCADE,
        related_name='lane_events',
    )
    track_id = models.IntegerField()
    lane_id = models.IntegerField(
        help_text='Lane index from left, computed from YOLOPv2 lane lines',
    )
    in_shuttle_lane = models.BooleanField(default=False)
    t_enter = models.FloatField()
    t_exit = models.FloatField()
    intersection_window_idx = models.IntegerField(
        default=-1,
        help_text='Index in AnalysisSession.intersection_windows, -1 if outside',
    )
    class_name = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ['camera', 't_enter']
        indexes = [
            models.Index(fields=['camera', 'track_id']),
            models.Index(fields=['camera', 'in_shuttle_lane']),
        ]

    def __str__(self):
        marker = '🚌' if self.in_shuttle_lane else ''
        return (f"{marker} track {self.track_id} lane {self.lane_id} "
                f"[{self.t_enter:.1f}–{self.t_exit:.1f}s]")


class ConflictEvent(models.Model):
    """
    Phase 5 — conflit (ou risque) entre la navette et un objet tracké
    pendant une fenêtre d'intersection.

    Conflit = objet en voie navette ET (TTC < seuil OU min_distance < seuil)
    pendant la fenêtre. Le signe de delta_t_s indique :
      delta_t_s > 0  → navette passe AVANT l'objet
      delta_t_s < 0  → l'objet est passé AVANT la navette
      |delta_t_s|    → marge temporelle (plus c'est petit, plus c'est critique)
    """

    class ConflictType(models.TextChoices):
        APPROACHING_FRONT = 'approaching_front', 'Approche frontale'
        SAME_LANE_AHEAD = 'same_lane_ahead', 'Devant en voie navette'
        CROSSING = 'crossing', 'Trajectoire transverse'

    session = models.ForeignKey(
        AnalysisSession, on_delete=models.CASCADE, related_name='conflicts'
    )
    camera = models.ForeignKey(
        CameraView, on_delete=models.CASCADE, related_name='conflicts'
    )
    track_id = models.IntegerField()
    class_name = models.CharField(max_length=50, blank=True)
    intersection_window_idx = models.IntegerField(default=-1)
    conflict_type = models.CharField(
        max_length=20, choices=ConflictType.choices,
        default=ConflictType.SAME_LANE_AHEAD,
    )
    navette_passed_first = models.BooleanField(null=True, blank=True)
    delta_t_s = models.FloatField(null=True, blank=True)
    min_distance_m = models.FloatField(null=True, blank=True)
    min_ttc_s = models.FloatField(null=True, blank=True)
    t_start = models.FloatField()
    t_end = models.FloatField()
    severity = models.CharField(max_length=10, default='info',
                                 help_text='info / warn / critical')

    class Meta:
        ordering = ['session', 't_start']
        indexes = [models.Index(fields=['session', 'severity'])]

    def __str__(self):
        return (f"⚠ {self.get_conflict_type_display()} track {self.track_id} "
                f"[{self.t_start:.1f}s] {self.severity}")


class TemporalSegment(models.Model):
    """Identified temporal segments (Phase 3)."""

    class SegmentType(models.TextChoices):
        CLOSE_FOLLOWING = 'close_following', 'Suivi rapproché'
        OVERTAKING = 'overtaking', 'Dépassement'
        CROSSING = 'crossing', 'Croisement'
        INTERSECTION_STOP = 'intersection_stop', 'Arrêt intersection'
        INSERTION_FRONT = 'insertion_front', 'Insertion devant navette'
        CUSTOM = 'custom', 'Personnalisé'

    session = models.ForeignKey(
        AnalysisSession,
        on_delete=models.CASCADE,
        related_name='segments'
    )
    segment_type = models.CharField(max_length=20, choices=SegmentType.choices)
    camera = models.ForeignKey(
        CameraView,
        null=True,
        on_delete=models.SET_NULL,
        related_name='segments'
    )
    start_time = models.FloatField()
    end_time = models.FloatField()
    metadata = models.JSONField(default=dict)

    class Meta:
        ordering = ['start_time']

    def __str__(self):
        return f"{self.get_segment_type_display()} [{self.start_time:.1f}s - {self.end_time:.1f}s]"
