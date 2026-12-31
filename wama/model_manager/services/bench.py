# -*- coding: utf-8 -*-
"""
Banc de comparaison de modeles, indexe sur la TACHE et non sur l'app.

Pourquoi pas par app : `bench_describer` etait nomme d'apres le describer, or `describer` n'est
pas une categorie de modele — c'est une app. Le vocabulaire que les modeles portent vraiment est
celui des taches (`ModelTask`). Un banc `detect` sert l'anonymizer ET le cam_analyzer ; un banc
par app en aurait fait deux (Fabien, 2026-08-05).

Ce que ce banc mesure, et ce qu'il ne mesure PAS
------------------------------------------------
Il rend des grandeurs COMPARABLES entre modeles sur un meme echantillon : latence, nombre de
sorties, confiance moyenne. Ce ne sont pas des notes de qualite. Compter des boites ne dit pas
si elles sont justes — un modele qui sature a `max_det` en produit 300 sans rien valoir. Sans
verite terrain, le banc classe des candidats a essayer ; **le juge final reste humain**, meme
precaution que la commande qu'il remplace.

Place dans l'echelle des signaux (`model_selector._quality_scalars`) : ce banc est le 3e etage,
la MESURE INTERNE — mais il ne mesure que des COUTS (latence, debit, chargement). Le seul
protocole qui persiste est celui de la generation de texte, et il persiste des DUREES
(`ModelRuntimeStat`, la boucle d'ETA), jamais une valeur de qualite : le tri par qualite reste
au banc tiers confronte (`benchmark_sync`) et a l'a priori (`model_quality`).
⚠ Constat périmé depuis le 2026-10-10 (corrigé le 2026-12-01) : les protocoles de `RECORDING`
rangent une QUALITÉ contre une référence (`ResultEvaluation` — rappel, vraies boîtes, LPIPS,
ordre en profondeur), que la sélection lit au premier étage (`internal_quality`).
"""
import logging
import os
import time
from pathlib import Path
from typing import Callable, Optional

from wama.common.catalog.measures import TASK_FAMILIES, translation_group
from wama.common.services.source_quota import time_waited
from wama.model_manager.models import AIModel, ModelTask

logger = logging.getLogger(__name__)

# Ultralytics plafonne les detections a 300 par defaut. Un compte EXACTEMENT egal a cette valeur
# est une saturation, pas une performance : on le signale au lieu de le presenter comme un score.
DETECTION_CAP = 300

# Generation de texte : plafond de jetons produits par passe (`num_predict`). Meme lecture que
# DETECTION_CAP — un modele qui atteint le plafond est SATURE, pas « prolixe ». La valeur
# est celle du banc llmfit (`bench.rs`, 2026-09-14) : assez longue pour que le debit se
# stabilise apres le prefill, assez courte pour qu'un lot de 3 passes tienne en une minute.
TOKEN_CAP = 300
GENERATION_RUNS = 3
# Chargement a froid : en dessous de ce seuil, `load_duration` d'Ollama mesure un modele DEJA
# resident (quelques ms de re-attachement), pas un chargement. Le plancher vit depuis le
# 2026-12-13 dans l'estimateur, qui l'applique a TOUT chargement appris (`record_load`).
from .eta_estimator import COLD_LOAD_FLOOR_S as COLD_LOAD_THRESHOLD_S  # noqa: E402


def models_for_task(task: str, *, installed_only: bool = True, secondary: bool = False):
    """Modeles du catalogue qui declarent cette tache. Le catalogue est la seule source.
    `secondary` (2026-12-18) : aussi ceux qui l'exercent en tâche SECONDAIRE (`capabilities['tasks']`
    — un modèle de conversation qui voit, pour décrire ou lire)."""
    from wama.model_manager.models import does_task
    qs = AIModel.objects.filter(is_available=True)
    if installed_only:
        qs = qs.filter(is_downloaded=True)
    if secondary:
        return [m for m in qs if does_task(m.capabilities, task)]
    return [m for m in qs if (m.capabilities or {}).get('task') == task]


def _bench_detection(entry: AIModel, sample: str, *, conf: float = 0.25) -> dict:
    """Familles vision d'Ultralytics : detect, segment, obb, pose, classify."""
    from ultralytics import YOLO

    start = time.perf_counter()
    y = YOLO(entry.local_path)
    load_time = time.perf_counter() - start

    start = time.perf_counter()
    results = y.predict(sample, verbose=False, conf=conf, device=0)
    inference = time.perf_counter() - start

    box_count, confidences = 0, []
    for r in results:
        for b in (r.boxes or []):
            box_count += 1
            try:
                confidences.append(float(b.conf))
            except Exception:
                pass

    return {
        'outputs': box_count,
        'mean_confidence': round(sum(confidences) / len(confidences), 3) if confidences else None,
        'load_s': round(load_time, 2),
        'inference_s': round(inference, 3),
        'saturated': box_count >= DETECTION_CAP,
    }


def _bench_depth(entry: AIModel, sample: str, **_) -> dict:
    """
    Profondeur monoculaire metrique (Depth Pro et candidats natifs `transformers`).

    Comme le reste du banc, ce ne sont PAS des notes de qualite : sans verite terrain (KITTI,
    lidar) on ne calcule pas d'AbsRel/delta1. On rend des grandeurs COMPARABLES entre candidats
    sur une meme image — latence, couverture de profondeur valide, mediane metrique, focale
    estimee. Le juge final (le re-calage du plan de sol dans cam_analyzer, metrique
    `placement_spread`) reste en aval.
    """
    import numpy as np
    from PIL import Image
    import torch
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    # Le dossier de FAMILLE est celui du moteur (`depth_engine.DEPTH_MODEL_DIR`, seul
    # domicile) : un candidat chargé par identifiant Hub sans `cache_dir=` atterrissait dans le
    # cache PARTAGÉ — la règle « le modèle principal par `cache_dir=` » (AGENTS.md) vaut pour
    # un candidat de banc comme pour le modèle retenu. Relevé par Fabien le 2026-09-14.
    from wama.common.backends.depth_engine import DEPTH_MODEL_DIR

    src = entry.local_path or entry.hf_repo
    cache = str(DEPTH_MODEL_DIR)
    device = 'cuda' if torch.cuda.is_available() else 'cpu'

    start = time.perf_counter()
    processor = AutoImageProcessor.from_pretrained(src, cache_dir=cache)
    model = AutoModelForDepthEstimation.from_pretrained(
        src, cache_dir=cache,
        torch_dtype=torch.float16 if device == 'cuda' else torch.float32).to(device).eval()
    load_time = time.perf_counter() - start

    image = Image.open(sample).convert('RGB')
    w0, h0 = image.size
    inputs = processor(images=image, return_tensors='pt').to(device)

    start = time.perf_counter()
    with torch.no_grad():
        outputs = model(**inputs)
    post = processor.post_process_depth_estimation(outputs, target_sizes=[(h0, w0)])[0]
    inference = time.perf_counter() - start

    depth = post['predicted_depth'].float().cpu().numpy()
    focal = post.get('focal_length')
    if focal is not None:
        try:
            focal = round(float(np.asarray(focal).reshape(-1)[0]), 1)
        except Exception:
            focal = None
    valid = np.isfinite(depth) & (depth > 0)
    coverage = round(float(valid.mean()), 3) if depth.size else None
    median = round(float(np.median(depth[valid])), 2) if valid.any() else None

    return {
        'outputs': int(valid.sum()),                 # pixels de profondeur valide
        'mean_confidence': coverage,              # couverture [0..1] (reutilise la colonne)
        'load_s': round(load_time, 2),
        'inference_s': round(inference, 3),
        'saturated': False,
        'median_m': median,
        'focal_px': focal,
    }


def _bench_description(entry: AIModel, sample: str, **_) -> dict:
    """Modeles vision-langage servis par Ollama — protocole repris de `bench_describer`."""
    from wama.model_manager.services.vision_probe import describe_image_ollama

    start = time.perf_counter()
    response = describe_image_ollama(sample, model=entry.name)
    duration = time.perf_counter() - start
    # `describe_image_ollama` rend un dict {'ok', 'description'|'error'} — ce protocole le lisait
    # comme une chaine (`.strip()` sur un dict → AttributeError avale par `run_bench`, donc CHAQUE
    # modele de legendage sortait « en erreur »). Corrige le 2026-09-14 en ecrivant le protocole
    # voisin ; un echec de la sonde est un RESULTAT et se rapporte comme tel.
    if not response.get('ok'):
        raise RuntimeError(response.get('error') or 'sonde vision muette')
    text = (response.get('description') or '').strip()
    return {
        'outputs': len(text.split()) if text else 0,
        'mean_confidence': None,
        'load_s': None,
        'inference_s': round(duration, 2),
        'saturated': False,
        'text': text,
    }


def _read_prompt(sample: str) -> str:
    """L'echantillon d'un banc de generation est un PROMPT : un fichier texte (chemin) ou la
    chaine elle-meme. Le fichier est la forme de la commande (`--media`), la chaine celle des
    appels programmatiques."""
    if sample and os.path.isfile(sample):
        return Path(sample).read_text(encoding='utf-8').strip()
    return (sample or '').strip()


def _ollama_generate(model: str, prompt: str, num_predict: int, timeout: int = 300) -> dict:
    """
    UN appel `POST /api/generate` non streame, rendu BRUT : c'est la reponse d'Ollama qui porte
    les temps natifs en nanosecondes (`eval_count`/`eval_duration` = generation,
    `prompt_eval_count`/`prompt_eval_duration` = prefill, `load_duration` = chargement,
    `total_duration`). On ne chronometre pas au mur : le mur ajoute le reseau et la
    serialisation, que le modele n'a pas a payer. Seul point HTTP du protocole — c'est lui
    que les tests remplacent.
    """
    import requests
    from wama.common.utils.ollama_host import ollama_base

    payload = {'model': model, 'prompt': prompt, 'stream': False,
               'options': {'num_predict': int(num_predict)}}
    # `trust_env=False` : Ollama est LOCAL — meme precaution que `vision_probe`/`llm_utils`.
    with requests.Session() as s:
        s.trust_env = False
        r = s.post(f"{ollama_base()}/api/generate", json=payload, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _ns_to_s(value) -> float:
    try:
        return round(float(value or 0) / 1e9, 3)
    except (TypeError, ValueError):
        return 0.0


def _bench_generation(entry: AIModel, sample: str, *, runs: int = GENERATION_RUNS,
                      num_predict: int = TOKEN_CAP, **_) -> dict:
    """
    Generation de texte servie par Ollama — le DEBIT (jetons/s), le prefill et le chargement.

    Ce que ce protocole mesure : le COUT d'un LLM sur ce materiel, la seule grandeur que WAMA
    ne mesurait pas encore pour cette famille (constate le 2026-09-14 en confrontant llmfit :
    `ModelRuntimeStat` avait une unite `token` a priori et AUCUN enregistrement). Il ne dit
    RIEN de la qualite des reponses — meme reserve que les autres protocoles : le banc tiers
    confronte (`benchmark_sync`) porte la qualite, ici on ne classe que des couts.

    Deroulement (repris du banc llmfit, `bench.rs`) : une passe de CHAUFFE, non comptee, qui
    charge le modele et dont `load_duration` donne le chargement a froid ; puis `runs` passes
    sur LE MEME prompt, `num_predict` jetons au plus. Un modele qui atteint le plafond a
    CHAQUE passe est marque sature — son `sorties` ne compare plus rien.

    Ce qu'il PERSISTE, et pourquoi c'est ici : chaque passe est une execution reelle
    → `eta_estimator.record_run(unit='token')`, bucketise par empreinte materielle. C'est la
    boucle d'ETA existante (les 8 apps media la nourrissent deja) ; les LLM y entrent par ce
    banc parce qu'aucune app LLM ne l'appelle. Rien d'autre n'est ecrit par le banc : ni
    `vram_gb`, ni un indice de qualite. L'empreinte VRAM de la chauffe suit la voie commune de la
    mesure au chargement (`ollama_host.measured_load` → `extra_info['vram_measured']`).

    ⚠ Ce protocole CHARGE un modele sur l'Ollama hote — la rampe VRAM qui a tue l'hote
    plusieurs fois (INFRA §crashs). Il respecte `WAMA_GPU_SAFE_MODE` comme ses jumeaux
    (triage VLM du smoke, describer) et refuse EN LE DISANT.
    """
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.model_manager.services.eta_estimator import record_run

    if gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement d'un LLM hote refuse")
    if entry.source != 'ollama':
        raise ValueError(f"protocole Ollama seulement (source={entry.source!r})")
    prompt = _read_prompt(sample)
    if not prompt:
        raise ValueError("prompt vide")

    # La CHAUFFE est l'appel qui charge le modèle : son empreinte se mesure à la carte et rejoint
    # le catalogue (`ollama_host.measured_load`, 2026-10-20) — le banc ne l'écrit pas lui-même.
    from wama.common.utils.ollama_host import learn_load, measured_load
    warmup = measured_load(entry.name, lambda: _ollama_generate(
        entry.name, 'Réponds simplement « ok ».', 8))
    load_s = _ns_to_s(warmup.get('load_duration'))
    cold = load_s >= COLD_LOAD_THRESHOLD_S
    # Le chargement s'apprend par la voie de tout appel à Ollama (2026-12-13) : la passe suivante
    # ne le repasse plus à `record_run`.
    learn_load(entry.name, warmup)

    run_results = []
    for _ in range(max(int(runs), 1)):
        d = _ollama_generate(entry.name, prompt, num_predict)
        tokens = int(d.get('eval_count') or 0)
        duration = _ns_to_s(d.get('eval_duration'))
        run_result = {
            'tokens': tokens,
            'generation_s': duration,
            'tokens_per_s': round(tokens / duration, 1) if tokens and duration else None,
            'prefill_ms': round(float(d.get('prompt_eval_duration') or 0) / 1e6, 1),
            'prompt_tokens': int(d.get('prompt_eval_count') or 0),
        }
        run_results.append(run_result)
        if tokens and duration:
            record_run(entry.model_key, size=tokens, unit='token', process_seconds=duration)

    throughputs = [p['tokens_per_s'] for p in run_results if p['tokens_per_s']]
    return {
        'outputs': round(sum(p['tokens'] for p in run_results) / len(run_results)),
        'mean_confidence': None,
        'load_s': load_s if cold else None,
        'inference_s': round(sum(p['generation_s'] for p in run_results) / len(run_results), 3),
        'saturated': all(p['tokens'] >= num_predict for p in run_results),
        'tokens_per_s': round(sum(throughputs) / len(throughputs), 1) if throughputs else None,
        'prefill_ms': round(sum(p['prefill_ms'] for p in run_results) / len(run_results), 1),
        'runs': run_results,
    }


# ── Rappel par CONTENANT (2026-10-10) — la premiere MESURE DE QUALITE de ce banc ─────────────
# Sans verite terrain des plaques, on mesure contre des CONTENANTS deja connus : une plaque
# appartient a un vehicule. La reference donne, image par image, les boites des vehicules (sorties
# d'un suivi deja valide) ; un vehicule PROCHE (boite d'au moins `min_height` px) est « trouve »
# si le centre d'une detection tombe dedans. Le taux MANQUE (1 - rappel) est une borne : un
# vehicule de profil n'a pas de plaque visible — il compte comme manque pour TOUS les modeles,
# donc l'ordre reste juste. La part des detections tombant dans un vehicule dit les fausses
# alertes (capot, logo, panneaux).
# Chaque modele passe par le MEME chemin que l'anonymizer (`detection_ensemble`), avec ses propres
# reglages (seuil mesure d'EgoBlur, agrandissement…) : on mesure ce qui floutera.
RECALL_PROTOCOL = 'containment_v1'
RECALL_APP, RECALL_OBJECT = 'model_manager', 'DetectionBench'


def beside_reference(sample: str, path: str) -> str:
    """Un chemin d'une référence de banc : RELATIF au fichier de référence (la règle des références
    sous la racine des jeux : aucun chemin du partage n'est écrit dans WAMA), ou absolu — rendu
    absolu et normalisé. Une seule écriture pour toutes les références (revérification du
    2026-12-02 : la règle était recopiée par chacune)."""
    if path and not os.path.isabs(path):
        return os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(sample)), path))
    return path


def keep_other_set(entry, object_type: str, metric: str, set_name: str) -> None:
    """Refuse de RANGER une mesure qui effacerait celle d'un AUTRE jeu (2026-12-02, l'arrivée de KITTI
    à côté de DIODE). Une mesure rangée est UNE ligne par modèle et par métrique
    (`ResultEvaluation`, `result_evaluation_one_per_item_metric`), et c'est elle que le tirage lit :
    changer le jeu qui la fonde est une décision, jamais l'effet de bord d'un `--record`. Appelé AVANT
    la mesure (rien ne se charge pour rien) ; remesurer le MÊME jeu remplace, comme toujours."""
    from wama.common.models import ResultEvaluation
    known = (ResultEvaluation.objects.filter(app=RECALL_APP, object_type=object_type,
                                             object_id=entry.pk, metric=metric)
             .values_list('reference_name', flat=True).first())
    if known and set_name and known != set_name:
        raise ValueError(f"{entry.model_key} : la mesure « {metric} » rangée vient de « {known} » ; "
                         f"ranger « {set_name} » l'effacerait, et le tirage la lit. Mesurer sans "
                         "--record, ou retirer d'abord l'ancienne mesure (une décision).")


def read_recall_reference(sample: str) -> dict:
    """La reference d'un banc de rappel (JSON) : `media` (chemin, relatif au fichier ou
    absolu), `class`, `min_height`, `containers` (une liste de boites [x1,y1,x2,y2] par image,
    dans l'ordre des images du media)."""
    import json
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    media = beside_reference(sample, ref.get('media') or '')
    if not (media and os.path.isfile(media) and ref.get('class') and ref.get('containers')):
        raise ValueError(f"{sample} : reference de rappel incomplete (media, class, containers)")
    ref['media'] = media
    ref.setdefault('min_height', 45)
    return ref


def containment_counts(doc: dict, ref: dict) -> dict:
    """Les comptes du rappel par contenant — sans interpretation (cf. en-tete du protocole)."""
    # « Dans un contenant » : le CENTRE de la détection dans sa boîte (élargie de 4 px pour les
    # fausses alertes) — la règle commune `box_centre_inside`, que les relations d'une description
    # de l'anonymizer lisent aussi (2026-11-25).
    from wama_data.functions.geometry.shapes import box_centre_inside
    by_index = {f['i']: f.get('d') or [] for f in doc.get('frames') or []}
    near = found = detections = inside = 0
    for index, containers in enumerate(ref['containers']):
        boxes = [d['box'] for d in by_index.get(index, [])]
        detections += len(boxes)
        inside += sum(any(box_centre_inside(b, c, margin=4) for c in containers) for b in boxes)
        for c in containers:
            if c[3] - c[1] >= ref['min_height']:
                near += 1
                found += any(box_centre_inside(b, c) for b in boxes)
    return {'near': near, 'found': found, 'missed': near - found, 'detections': detections,
            'inside': inside}


def _bench_recall(entry: AIModel, sample: str, *, conf: float = 0.25, record: bool = False,
                  sweep: bool = False, **_) -> dict:
    """Le rappel d'UN modele sur une reference de contenants ; `record` range la mesure
    (`ResultEvaluation`, une ligne par modele — l'etage 3 de l'echelle des signaux) ; `sweep` le
    lit aussi à chaque cran de `SWEEP_THRESHOLDS` (une seule passe du modèle)."""
    import hashlib

    from wama.common.services.detection_ensemble import DetectorSet
    from wama.common.services.model_coverage import class_measure_detail, miss_metric
    from wama.common.utils.detections import floor_of

    ref = read_recall_reference(sample)
    frames = max(len(ref['containers']), 1)
    # Le chargement du modèle HORS du temps (2026-10-11 : il y était compté, d'où des ms par image
    # qui mesuraient aussi le chargement) ; le média copié en local par le chronomètre. Pas de
    # passe de chauffe : sur une vidéo elle doublerait le banc — la première image porte donc
    # l'initialisation du GPU, une part négligeable sur des centaines d'images.
    detectors = DetectorSet([_bench_descriptor(entry, ref['class'])])
    grid = sweep_grid(conf, sweep)
    clock = _SpeedClock(warm_up=False)
    try:
        doc = clock.detect(detectors, ref['media'], classes2blur=[ref['class']],
                           detection_threshold=grid[0])
    finally:
        clock.close()
    elapsed = clock.total
    if not sweep:          # un balayage ne détecte pas au seuil de l'app : hors boucle d'ETA
        clock.record(entry.model_key, frames)
    by_threshold = {t: containment_counts(kept, ref) for t, kept in at_thresholds(doc, grid).items()}
    swept = sweep_rows(by_threshold, floor_of(doc)) if sweep else None
    counts = by_threshold[round(float(conf), 3)]
    miss = round(counts['missed'] / counts['near'], 4) if counts['near'] else None
    if record and miss is not None:
        with open(sample, 'rb') as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        write_bench_note(
            dict(app=RECALL_APP, object_type=RECALL_OBJECT, object_id=entry.pk,
                 metric=miss_metric(ref['class'])),
            {'model_key': entry.model_key, 'value': miss, 'direction': 'lower',
                      'protocol': RECALL_PROTOCOL, 'reference_sha256': digest,
                      'reference_name': os.path.basename(sample),
                      'detail': {'errors': counts['missed'], 'reference_length': counts['near'],
                                 'unit': 'object', 'detections': counts['detections'],
                                 'inside': counts['inside'], 'threshold': conf,
                                 'ms_per_frame': round(1000 * elapsed / frames, 1),
                                 # Rangée sous SA classe : la cascade commune la lit par famille.
                                 **class_measure_detail(ref['class'], os.path.basename(sample),
                                                        counts['missed'], counts['near']),
                                 **({'sweep': swept} if swept else {})}})
    return {
        'outputs': counts['detections'],
        'mean_confidence': None,
        'load_s': None,
        'inference_s': round(elapsed, 2),
        'saturated': False,
        'recall': round(1 - miss, 3) if miss is not None else None,
        'inside_rate': round(counts['inside'] / counts['detections'], 3)
        if counts['detections'] else None,
        'ms_per_frame': round(1000 * elapsed / frames, 1), 'sweep': swept,
    }


# ── Rappel et precision sur VRAIES boites (2026-10-10) — un jeu annote, lu dans son format natif ─
# La reference ne recopie pas les boites : elle DESIGNE le fichier d'annotation publie et son
# format (`dataset_formats.READERS`), en chemins RELATIFS a elle-meme — elle survit au deplacement
# de l'arborescence des jeux (`WAMA_APPRENTISSAGE §8bis`). Premier jeu : WIDER FACE val.
# Appariement glouton par confiance decroissante a IoU >= `iou` : un objet trouve = vrai positif ;
# une detection sans objet = fausse alerte, SAUF si elle tombe sur un objet que le jeu marque
# lui-meme inexploitable (`ignore`). Le rappel se lit aussi par TAILLE d'objet (hauteur en
# pixels) : c'est la ou un detecteur de visages lache dans une foule.
BOXES_PROTOCOL = 'boxes_iou50_v1'
BOXES_OBJECT = 'DetectionBenchBoxes'
SIZE_BUCKETS = ((16, 'tiny'), (32, 'small'), (96, 'medium'), (10 ** 9, 'large'))

# ── Temps PROPRE de traitement (2026-10-11) — ce que le curseur rapide/qualité peut comparer ──
# Le temps « mur » d'un banc sur le partage réseau des jeux mesure surtout le partage : le premier
# modèle d'une campagne lit des images que les suivants retrouvent en cache (mesuré : 537 ms pour
# le plus petit lindevs, 133 pour le plus gros). Le temps propre lit l'image depuis une copie
# LOCALE faite hors chronomètre, sur un modèle déjà chargé et une première passe de chauffe
# écartée : c'est ce que coûte une image à l'anonymizer (décodage + ses passes + le modèle).
# Il va dans la boucle d'ETA COMMUNE, comme les jetons d'un LLM (`_bench_generation`) : secondes
# par image sous la clé de catalogue du modèle, sur ce matériel (`_SpeedClock.record`). C'est là
# que le curseur de toutes les apps lit la vitesse (`eta_estimator.comparable_speeds`).
#: Taille de l'échantillon régulier d'une mesure de vitesse seule (`detect-speed`).
SPEED_SAMPLE = 200
#: Unité de la vitesse d'un détecteur : une image analysée, photo ou image de vidéo.
IMAGE_UNIT = 'image'


class _SpeedClock:
    """Chronomètre du temps propre : `detect` copie le média dans un dossier local (hors temps),
    chauffe le modèle sur le premier, puis ne compte que l'appel de détection."""

    def __init__(self, warm_up: bool = True):
        import tempfile
        self.folder = tempfile.mkdtemp(prefix='wama-bench-')
        self.warm_up, self.total, self.count = warm_up, 0.0, 0

    def detect(self, detectors, path: str, **kwargs) -> dict:
        import shutil
        local = os.path.join(self.folder, 'item' + os.path.splitext(path)[1].lower())
        shutil.copyfile(path, local)
        if self.warm_up:
            detectors.detect(media_path=local, **kwargs)
            self.warm_up = False
        start = time.perf_counter()
        doc = detectors.detect(media_path=local, **kwargs)
        self.total += time.perf_counter() - start
        self.count += 1
        return doc

    def ms_per_item(self, items: int = 0) -> Optional[float]:
        """Moyenne par image ; `items` = nombre d'images d'une vidéo (sinon un appel = une image)."""
        n = items or self.count
        return round(1000 * self.total / n, 1) if n else None

    def record(self, model_key: str, items: int = 0) -> Optional[float]:
        """Range le temps propre dans la boucle d'ETA commune (`eta_estimator.record_run`) : une
        exécution réelle de `items` images (sinon une par appel), hors chargement. Rend les ms par
        image, None sans mesure."""
        from wama.model_manager.services.eta_estimator import record_run
        n = items or self.count
        if not n:
            return None
        record_run(model_key, size=n, unit=IMAGE_UNIT, process_seconds=self.total)
        return self.ms_per_item(n)

    def close(self):
        import shutil
        shutil.rmtree(self.folder, ignore_errors=True)


def _sampled(entries: list, limit: int) -> list:
    """Échantillon RÉGULIER, reproductible, de `limit` éléments (0 = tous)."""
    if limit and limit < len(entries):
        step = len(entries) / limit
        return [entries[int(k * step)] for k in range(limit)]
    return entries


def benchmark_reference(name: str) -> str:
    """Le fichier de reference du banc `name`, sous la racine des jeux de donnees — resolue par la
    brique commune des espaces distants (`mirror_sync.resolve_remote_root`, surchargeable par
    `WAMA_DATASETS_ROOT`) : aucun chemin du partage n'est ecrit dans WAMA."""
    from wama.common.services.mirror_sync import resolve_remote_root
    return os.path.join(resolve_remote_root('DATASETS', 'WAMA_DATASETS_ROOT'), 'benchmarks', name,
                        'reference.json')


def read_boxes_reference(sample: str) -> dict:
    """Une reference « vraies boites » : `class`, `format`, `images` (dossier), `annotations`
    (fichier, ou dossier d'étiquettes pour YOLO), `iou`, `reader_options` (ex. `class_ids`) —
    chemins relatifs au fichier de reference ou absolus."""
    import json
    from wama.common.utils.dataset_formats import READERS
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    for key in ('images', 'annotations'):
        if ref.get(key):
            ref[key] = beside_reference(sample, ref[key])
    if ref.get('format') not in READERS:
        raise ValueError(f"{sample} : format inconnu {ref.get('format')!r} ({', '.join(READERS)})")
    if not (ref.get('class') and os.path.isdir(ref.get('images') or '')
            and os.path.exists(ref.get('annotations') or '')):
        raise ValueError(f"{sample} : reference incomplete (class, images, annotations)")
    ref.setdefault('iou', 0.5)
    ref['entries'] = READERS[ref['format']](ref['annotations'], **(ref.get('reader_options') or {}))
    return ref


def _iou(a, b) -> float:
    from wama.common.utils.detections import _iou as iou
    return iou(a, b)


# ── Balayage de SEUILS (2026-11-26, `ROADMAP §17quater` étape 2b) ─────────────────────────────────
# Les détecteurs passent UNE fois, au plus bas seuil de la grille ; chaque seuil se lit ensuite par
# la règle commune du seuil de floutage (`detections.confident`), sans repasser le modèle. C'est ce
# qui mesure le PLANCHER (ce que l'on gagne encore en dessous de `DETECTION_FLOOR`), les seuils par
# défaut d'une classe (rappel et précision à chaque cran) et le SURCOÛT de la qualification (les
# objets entre le plancher et le seuil sont suivis et qualifiés sans être floutés).
# ⚠ Un détecteur qui garde son PROPRE seuil (EgoBlur, SAM3 : `threshold_for`) ignore la grille sous
# lui : son document le dit (`conf_floor`), et ces crans-là ne sont pas rendus — on ne mesure pas
# ce qui n'a pas été gardé.
#: La grille d'un balayage ; son premier cran est le seuil auquel les détecteurs passent.
SWEEP_THRESHOLDS = (0.02, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90)


def sweep_grid(conf: float, sweep: bool) -> list:
    """Les seuils lus : `conf` seul, ou `conf` et la grille du balayage."""
    return sorted({round(float(conf), 3)} | (set(SWEEP_THRESHOLDS) if sweep else set()))


def at_thresholds(doc: dict, grid) -> dict:
    """Le document à chaque seuil de `grid` — la règle du seuil de floutage, une copie par
    seuil. Sous son `conf_floor`, il est rendu tel quel (tout ce qu'il garde est au-dessus) ; le
    balayage ne rend pas ces crans-là (`sweep_rows`)."""
    from wama.common.utils.detections import confident
    return {t: confident(doc, t) for t in grid}


def _found(doc: dict) -> list:
    return [(d['box'], d.get('conf', 1.0)) for f in doc.get('frames') or [] for d in f['d']]


def sweep_rows(totals: dict, floor=None) -> dict:
    """Les comptes d'un balayage, cran par cran ({seuil: comptes}), en rappel / précision /
    détections — la forme gardée au détail d'une mesure (`detail['sweep']`). Les crans sous le
    plancher réellement appliqué (`floor`) ne sont pas rendus : rien n'y a été gardé."""
    rows = {}
    for t, c in sorted(totals.items()):
        if floor is not None and t < floor - 1e-9:
            continue
        truth = c.get('truth') or c.get('near') or 0
        hits = c['tp'] if 'tp' in c else c.get('found', 0)
        detections = c['tp'] + c['fp'] if 'tp' in c else c.get('detections', 0)
        row = {'recall': round(hits / truth, 4) if truth else None, 'detections': detections}
        if 'tp' in c:
            row['precision'] = round(c['tp'] / detections, 4) if detections else None
            row['tp'] = c['tp']              # les comptes exacts : l'étalonnage les relit
        elif detections:
            row['inside_rate'] = round(c.get('inside', 0) / detections, 4)
        rows[f'{t:.2f}'] = row
    return rows


def _bucket(box) -> str:
    h = box[3] - box[1]
    return next(name for ceiling, name in SIZE_BUCKETS if h < ceiling)


def merged(found, iou: float = 0.5) -> list:
    """Les detections d'UNE image sans leurs DOUBLONS : un meme objet vu a deux echelles (une
    image passe native ET agrandie) ou par deux modeles d'un ensemble donne deux boites. Pour
    flouter c'est sans effet — les zones se reunissent —, pour une PRECISION c'est une fausse
    alerte fictive (mesure le 2026-10-10 : 44 % de precision « perdue » sur WIDER par ce seul
    doublon). Suppression glouton par confiance, comme la NMS d'un detecteur."""
    kept = []
    for box, conf in sorted(found, key=lambda x: -x[1]):
        if all(_iou(box, k[0]) < iou for k in kept):
            kept.append((box, conf))
    return kept


def match_boxes(found, truth, ignore, iou: float = 0.5) -> dict:
    """Comptes d'UNE image : `found` = [(box, conf)], `truth`/`ignore` = [box]. Les doublons de
    `found` sont fusionnes d'abord (`merged`)."""
    found = merged(found, iou)
    taken, tp, fp = set(), 0, 0
    hit_buckets = {}
    for box, _conf in sorted(found, key=lambda x: -x[1]):
        best, best_iou = None, iou
        for k, gt in enumerate(truth):
            if k in taken:
                continue
            value = _iou(box, gt)
            if value >= best_iou:
                best, best_iou = k, value
        if best is not None:
            taken.add(best)
            tp += 1
            name = _bucket(truth[best])
            hit_buckets[name] = hit_buckets.get(name, 0) + 1
        elif not any(_iou(box, g) >= iou for g in ignore):
            fp += 1
    totals = {}
    for gt in truth:
        name = _bucket(gt)
        totals[name] = totals.get(name, 0) + 1
    return {'truth': len(truth), 'tp': tp, 'fp': fp, 'hit_buckets': hit_buckets,
            'truth_buckets': totals}


def _bench_boxes(entry: AIModel, sample: str, *, conf: float = 0.25, record: bool = False,
                 limit: int = 0, sweep: bool = False, **_) -> dict:
    """Rappel et precision d'UN modele sur un jeu annote (par le chemin de l'anonymizer) ;
    `sweep` les lit aussi à chaque cran de `SWEEP_THRESHOLDS` (une seule passe du modèle)."""
    from wama.common.services.detection_ensemble import DetectorSet
    from wama.common.services.model_coverage import class_measure_detail, miss_metric
    from wama.common.utils.detections import floor_of

    ref = read_boxes_reference(sample)
    if record and not sweep:
        keep_other_set(entry, BOXES_OBJECT, miss_metric(ref['class']), ref.get('name'))
    entries = _sampled(ref['entries'], limit)
    detectors = DetectorSet([_bench_descriptor(entry, ref['class'])])
    grid = sweep_grid(conf, sweep)
    totals = {'truth': 0, 'tp': 0, 'fp': 0}
    by_threshold = {}
    buckets = {}
    floors = set()
    clock = _SpeedClock()
    start = time.perf_counter()
    try:
        for item in entries:
            doc = clock.detect(detectors, os.path.join(ref['images'], item['path']),
                               classes2blur=[ref['class']], detection_threshold=grid[0])
            floors.add(floor_of(doc))
            for t, kept in at_thresholds(doc, grid).items():
                counts = match_boxes(_found(kept), item['boxes'], item['ignore'], ref['iou'])
                row = by_threshold.setdefault(t, {'truth': 0, 'tp': 0, 'fp': 0})
                for k in row:
                    row[k] += counts[k]
                if t != round(float(conf), 3):
                    continue
                for k in totals:
                    totals[k] += counts[k]
                for name, n in counts['truth_buckets'].items():
                    b = buckets.setdefault(name, [0, 0])
                    b[1] += n
                    b[0] += counts['hit_buckets'].get(name, 0)
    finally:
        clock.close()
    elapsed = time.perf_counter() - start
    # Un balayage ne détecte pas au seuil de l'app : son temps n'entre pas dans la boucle d'ETA.
    ms_per_item = clock.ms_per_item() if sweep else clock.record(entry.model_key)
    floor = max((f for f in floors if f is not None), default=None)
    swept = sweep_rows(by_threshold, floor) if sweep else None
    missed = totals['truth'] - totals['tp']
    miss = round(missed / totals['truth'], 4) if totals['truth'] else None
    detections = totals['tp'] + totals['fp']
    precision = round(totals['tp'] / detections, 4) if detections else None
    by_size = {name: {'found': f, 'truth': t, 'recall': round(f / t, 3) if t else None}
               for name, (f, t) in buckets.items()}
    # Un BALAYAGE ne range que son étalonnage : sa mesure principale (souvent sur un échantillon,
    # `--limit`) ne remplace pas celle qu'emploie le choix des modèles.
    if record and miss is not None and not sweep:
        from wama.common.utils.dataset_formats import annotations_digest
        digest = annotations_digest(ref['annotations'])
        write_bench_note(
            dict(app=RECALL_APP, object_type=BOXES_OBJECT, object_id=entry.pk,
                 metric=miss_metric(ref['class'])),
            {'model_key': entry.model_key, 'value': miss, 'direction': 'lower',
                      'protocol': BOXES_PROTOCOL, 'reference_sha256': digest,
                      'reference_name': ref.get('name') or os.path.basename(sample),
                      'detail': {'errors': missed, 'reference_length': totals['truth'],
                                 'unit': 'object', 'images': len(entries),
                                 'false_positives': totals['fp'], 'precision': precision,
                                 'by_size': by_size, 'threshold': conf,
                                 'ms_per_image': round(1000 * elapsed / max(len(entries), 1), 1),
                                 # Rangée sous SA classe : la cascade commune la lit par famille.
                                 **class_measure_detail(ref['class'],
                                                        ref.get('name') or os.path.basename(sample),
                                                        missed, totals['truth']),
                                 **({'sweep': swept} if swept else {})}})
    if record and swept:
        # L'ÉTALONNAGE (2026-11-27) : le balayage gardé par (modèle, classe, jeu), sans valeur —
        # il n'entre pas dans le choix des modèles (`score_calibration`, ①).
        from wama.common.utils.dataset_formats import annotations_digest
        from wama.model_manager.services.score_calibration import record_sweep
        record_sweep(entry, label=ref['class'], sweep=swept,
                     reference_name=ref.get('name') or os.path.basename(os.path.dirname(sample)),
                     reference_sha256=annotations_digest(ref['annotations']), floor=floor)
    return {
        'outputs': detections, 'mean_confidence': None, 'load_s': None,
        'inference_s': round(elapsed, 2), 'saturated': False,
        'recall': round(1 - miss, 3) if miss is not None else None,
        'precision': precision, 'by_size': by_size,
        'ms_per_frame': ms_per_item, 'sweep': swept,
    }


def _bench_speed(entry: AIModel, sample: str, *, conf: float = 0.25, record: bool = False,
                 limit: int = 0, **_) -> dict:
    """Le temps PROPRE seul d'un détecteur, sur un échantillon régulier d'un jeu annoté
    (`SPEED_SAMPLE` images par défaut) — sans refaire le rappel, qui ne dépend pas de la machine.
    Comme tout passage de détecteur du banc, il va dans la boucle d'ETA commune
    (`_SpeedClock.record`) : c'est le geste à rejouer après un changement de carte ou de
    librairie."""
    from wama.common.services.detection_ensemble import DetectorSet

    ref = read_boxes_reference(sample)
    entries = _sampled(ref['entries'], limit or SPEED_SAMPLE)
    detectors = DetectorSet([_bench_descriptor(entry, ref['class'])])
    clock = _SpeedClock()
    try:
        for item in entries:
            clock.detect(detectors, os.path.join(ref['images'], item['path']),
                         classes2blur=[ref['class']], detection_threshold=conf)
    finally:
        clock.close()
    return {'outputs': None, 'mean_confidence': None, 'load_s': None,
            'inference_s': round(clock.total, 2), 'saturated': False,
            'ms_per_frame': clock.record(entry.model_key)}


# ── Agrandissement « PAR CONSTRUCTION » (2026-10-14) — une vérité exacte sans humain ─────────
# `WAMA_QUALITE §4` (⑤, la vérité la plus gratuite de toutes) : on RÉDUIT une image nette du
# facteur du modèle (bicubique), le modèle l'agrandit, et sa sortie se compare à l'ORIGINAL. La
# métrique retenue est LPIPS (distance perceptuelle, plus bas = mieux — décision de Fabien : ce que
# l'œil juge sur une photo agrandie ; PSNR et SSIM pourront s'y ajouter, chacun son échelle).
# Le PROTOCOLE porte le facteur : ×2 et ×4 ne se mesurent pas sur la même image d'entrée, ce sont
# deux populations (`internal_quality`). Chaque modèle passe par le MÊME chemin que l'enhancer
# et la sortie commune (`backend_for_key` → classe du moteur déclaré, identifiant de SON
# vocabulaire). La vitesse va dans la boucle d'ETA commune (secondes par MÉGAPIXEL d'entrée, clé
# de catalogue, ce matériel) — c'est là que le curseur lit le coût (`comparable_speeds`).
UPSCALE_PROTOCOL = 'bicubic_x{scale}_v1'
UPSCALE_OBJECT = 'UpscaleBench'
UPSCALE_METRIC = 'lpips'
# Le DÉBRUITAGE se mesure par le même geste (2026-12-04) : l'image nette reçoit un bruit CONNU, le
# modèle (facteur 1) la restaure, et sa sortie se compare à l'original. C'est ce qui départage les
# débruiteurs que le sélecteur tire par leur tâche (`ai_upscaler.image_denoiser`). Le bruit est tiré
# du NOM de l'image : chaque modèle restaure exactement la même.
DENOISE_SIGMA = 25
DENOISE_PROTOCOL = 'gaussian{sigma}_v1'
DENOISE_OBJECT = 'DenoiseBench'
#: Unité de la vitesse d'un agrandisseur : un mégapixel d'ENTRÉE.
MEGAPIXEL_UNIT = 'megapixel'
#: Extensions lues comme images d'une référence « dossier d'images » — celles des jeux publiés
#: (`dataset_formats`, le même ensemble ; revérification du 2026-12-02 : elles étaient recopiées ici).
from wama.common.utils.dataset_formats import IMAGE_EXTENSIONS  # noqa: E402


def read_image_reference(sample: str) -> dict:
    """Une référence « dossier d'images nettes » : `images` (dossier, relatif au fichier de
    référence ou absolu) ; `entries` = les noms d'images, triés (ordre reproductible)."""
    import json
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    images = beside_reference(sample, ref.get('images') or '')
    if not os.path.isdir(images):
        raise ValueError(f"{sample} : dossier d'images introuvable ({images})")
    ref['images'] = images
    ref['entries'] = sorted(n for n in os.listdir(images) if n.lower().endswith(IMAGE_EXTENSIONS))
    if not ref['entries']:
        raise ValueError(f"{sample} : aucune image dans {images}")
    return ref


#: L'instrument LPIPS au catalogue (2026-10-16) : une ligne de tâche `quality-metric`, que le
#: model manager installe, vérifie et désinstalle comme tout modèle — la dorsale AlexNet de
#: torchvision était tirée par `torch.hub` au premier banc, à côté de la route d'installation.
LPIPS_WEIGHTS = 'alexnet-owt-7be5be79.pth'
#: Le fichier DÉCLARÉ (pilote `files`) : la version officielle de torchvision (source déclarée
#: `pytorch_download`), taille et empreinte MESURÉES le 2026-10-16 sur le fichier installé — son nom
#: porte le début de cette empreinte (`7be5be79`), la convention de `torch.hub`.
LPIPS_FILES = [
    {'path': LPIPS_WEIGHTS, 'size': 244408911,
     'sha256': '7be5be791159472b1fbf3c69796f7cb30dca7ad8466c2df70058c37116cdee02',
     'origin': {'source': 'pytorch_download', 'file': f'models/{LPIPS_WEIGHTS}'}},
]
#: Rangée sous la source d'où vient son fichier déclaré (2026-10-27 — ex-`custom:`) : la source se
#: lit sur l'ORIGINE du fichier, elle n'est pas écrite une seconde fois.
LPIPS_KEY = f"{LPIPS_FILES[0]['origin']['source']}:lpips-alexnet"


def lpips_folder() -> Path:
    from django.conf import settings
    return Path(settings.MODEL_PATHS['vision']['lpips'])


def _quality_metric():
    """L'instrument LPIPS, chargé — par la porte commune (`backend_instance_for_key(LPIPS_KEY)`,
    backend du contrat `quality-metric`, gardé chargé par le cache commun). Sa dorsale AlexNet est
    celle que le model manager installe : absente, elle s'installe par la route et le banc ATTEND
    (`model_readiness.install_and_wait`, le banc est une commande). Jamais dans le $HOME, où
    `torch.hub` la rangeait de lui-même. Jusqu'au 2026-11-07, le banc le chargeait lui-même
    (`lpips_metric`). Toujours absente après l'attente, c'est le backend qui le DIT à son `load`."""
    from wama.common.backends.manager import backend_instance_for_key
    from wama.common.utils.model_readiness import install_and_wait
    if not (lpips_folder() / LPIPS_WEIGHTS).exists():
        install_and_wait(LPIPS_KEY, console=logger.info)
    metric = backend_instance_for_key(LPIPS_KEY)
    metric.load(LPIPS_KEY)
    return metric


def noisy(image, name: str, sigma: int = DENOISE_SIGMA):
    """`image` avec un bruit gaussien d'écart-type `sigma` (sur 255), le même à chaque appel pour
    un même nom d'image."""
    import zlib

    import numpy as np
    rng = np.random.default_rng(zlib.crc32(name.encode('utf-8')))
    return np.clip(image + rng.normal(0, sigma, image.shape), 0, 255).round().astype(image.dtype)


def _bench_upscale(entry: AIModel, sample: str, *, record: bool = False, limit: int = 0,
                   **_) -> dict:
    """LPIPS d'UN modèle de restauration d'image sur une référence d'images nettes : un agrandisseur
    reçoit l'image réduite de SON facteur, un débruiteur l'image bruitée (`noisy`)."""
    import hashlib

    import cv2

    from wama.common.backends.manager import backend_for_key
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.model_keys import backend_model_id
    from wama.model_manager.services.eta_estimator import record_run

    if gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement du modèle refusé")
    denoising = (entry.capabilities or {}).get('task') == ModelTask.DENOISE.value
    scale = 1 if denoising else int((entry.capabilities or {}).get('scale') or 0)
    if scale < 2 and not denoising:
        raise ValueError(f"capacité `scale` absente ou < 2 ({scale}) : rien à agrandir")
    object_type = DENOISE_OBJECT if denoising else UPSCALE_OBJECT
    protocol = (DENOISE_PROTOCOL.format(sigma=DENOISE_SIGMA) if denoising
                else UPSCALE_PROTOCOL.format(scale=scale))
    backend_class = backend_for_key(entry.model_key)
    if backend_class is None:
        raise RuntimeError(f"{entry.model_key} : aucun backend résolu depuis le catalogue")
    ref = read_image_reference(sample)
    if record:
        keep_other_set(entry, object_type, UPSCALE_METRIC, ref.get('name'))
    entries = _sampled(ref['entries'], limit)
    metric = _quality_metric()
    upscaler = backend_class(model_name=backend_model_id(entry.model_key))
    total, elapsed, megapixels, warm = 0.0, 0.0, 0.0, True
    try:
        for name in entries:
            hr = cv2.imread(os.path.join(ref['images'], name))
            if hr is None:
                raise ValueError(f"image illisible : {name}")
            h, w = (hr.shape[0] // scale) * scale, (hr.shape[1] // scale) * scale
            hr = hr[:h, :w]
            lr = (noisy(hr, name) if denoising else
                  cv2.resize(hr, (w // scale, h // scale), interpolation=cv2.INTER_CUBIC))
            if warm:                      # chauffe : chargement de la session, non comptée
                upscaler.upscale_image(lr)
                warm = False
            start = time.perf_counter()
            sr = upscaler.upscale_image(lr)
            elapsed += time.perf_counter() - start
            megapixels += lr.shape[0] * lr.shape[1] / 1e6
            if sr.shape != hr.shape:
                raise ValueError(f"{name} : sortie {sr.shape[:2]} au lieu de {hr.shape[:2]}")
            total += metric.score(image=sr, reference=hr)
    finally:
        upscaler.close()
    count = len(entries)
    if megapixels:
        record_run(entry.model_key, size=megapixels, unit=MEGAPIXEL_UNIT, process_seconds=elapsed)
    mean = round(total / count, 4)
    if record:
        # L'identité de la référence : son fichier ET les images retenues (un échantillon `limit`
        # est une autre population que le jeu entier).
        digest = hashlib.sha256()
        with open(sample, 'rb') as f:
            digest.update(f.read())
        digest.update('\n'.join(entries).encode('utf-8'))
        write_bench_note(
            dict(app=RECALL_APP, object_type=object_type, object_id=entry.pk, metric=UPSCALE_METRIC),
            {'model_key': entry.model_key, 'value': mean, 'direction': metric.direction,
                      'protocol': protocol,
                      'reference_sha256': digest.hexdigest(),
                      'reference_name': ref.get('name') or os.path.basename(sample),
                      'detail': {'errors': round(total, 4), 'reference_length': count,
                                 'unit': 'image', 'scale': scale,
                                 'ms_per_megapixel': round(1000 * elapsed / megapixels, 1)
                                 if megapixels else None}})
    return {'outputs': count, 'mean_confidence': None, 'load_s': None,
            'inference_s': round(elapsed, 2), 'saturated': False, 'lpips': mean,
            'scale': scale, 'ms_per_frame': round(1000 * elapsed / count, 1) if count else None}


# ── Profondeur : l'ORDRE des objets (2026-12-01) — ce dont l'anonymizer se sert ───────────────
# L'anonymizer CLASSE : le plan d'un objet, son rang. (Sa plage de profondeur floutée se règle en
# MÈTRES depuis le 2026-12-01, `detections.depth_meters` : ce banc ne mesure PAS l'exactitude des
# mètres, seulement l'ordre — la plage n'admet qu'un modèle métrique, `metric_depth`, faute de
# mesure de l'échelle à ce jour.) On mesure donc l'ordre, sans lidar :
# sur un jeu de visages annotés (WIDER FACE val, la référence « vraies boîtes »), de deux visages
# d'une même image dont l'un est nettement plus grand (`DEPTH_ORDER_RATIO`), le plus grand est le
# plus proche. Une paire est MAL CLASSÉE quand le modèle ne le met pas devant — sa profondeur est
# lue sous la boîte par la mesure de la qualification (`detection_attributes.depth_of`). Le banc
# du 2026-11-25 (même arbitre, sur des images de cards) avait donné ZoeDepth 96,2 % et Depth Pro
# 96,3 % ; ranger cette mesure ici la fait entrer au tirage, avec son incertitude (item = image).
DEPTH_ORDER_PROTOCOL = 'size_order_v1'
DEPTH_ORDER_OBJECT = 'DepthOrderBench'
DEPTH_ORDER_METRIC = 'depth_misordered'
#: Un visage compte s'il mesure au moins cette hauteur (px) : en dessous, la carte de profondeur
#: n'a presque rien sous la boîte.
DEPTH_ORDER_MIN_HEIGHT = 24
#: L'arbitre ne juge qu'une paire nettement inégale : la taille réelle des têtes varie, pas assez
#: pour inverser un rapport de 1,5.
DEPTH_ORDER_RATIO = 1.5
#: Images par défaut (celles qui portent au moins une paire jugeable), échantillon régulier.
DEPTH_ORDER_SAMPLE = 120
PAIR_UNIT = 'pair'


def depth_order_pairs(boxes, *, min_height: float = DEPTH_ORDER_MIN_HEIGHT,
                      ratio: float = DEPTH_ORDER_RATIO) -> list:
    """Les paires JUGEABLES d'une image — `[(proche, lointain)]` d'indices dans `boxes` : deux
    boîtes assez hautes, la première au moins `ratio` fois plus haute que la seconde."""
    heights = [(k, float(b[3]) - float(b[1])) for k, b in enumerate(boxes)]
    tall = [(k, h) for k, h in heights if h >= min_height]
    return [(a, b) for a, ha in tall for b, hb in tall if a != b and ha >= ratio * hb]


def misordered(depths: dict, pairs) -> tuple:
    """`(mal classées, jugées)` : une paire dont l'un des deux n'a pas de profondeur n'est pas
    jugée ; une égalité est une erreur (le modèle ne met pas le plus grand devant)."""
    judged = [(near, far) for near, far in pairs
              if depths.get(near) is not None and depths.get(far) is not None]
    return sum(depths[near] >= depths[far] for near, far in judged), len(judged)


def _bench_depth_order(entry: AIModel, sample: str, *, record: bool = False, limit: int = 0,
                       **_) -> dict:
    """La part de paires mal classées en profondeur d'UN modèle (cf. `DEPTH_ORDER_PROTOCOL`)."""
    import hashlib

    import cv2
    import numpy as np

    from wama.common.backends.depth_engine import clear_model_cache
    from wama.common.backends.manager import backend_instance_for_key
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.detection_attributes import depth_of

    if gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement d'un modèle de profondeur refusé")
    ref = read_boxes_reference(sample)
    if record:
        keep_other_set(entry, DEPTH_ORDER_OBJECT, DEPTH_ORDER_METRIC, ref.get('name'))
    judgeable = [item for item in ref['entries'] if depth_order_pairs(item['boxes'])]
    entries = _sampled(judgeable, limit or DEPTH_ORDER_SAMPLE)
    backend = backend_instance_for_key(entry.model_key)
    backend.load()
    per_item, elapsed, warm = {}, 0.0, True
    try:
        for item in entries:
            image = cv2.imread(os.path.join(ref['images'], item['path']))
            if image is None:
                raise ValueError(f"image illisible : {item['path']}")
            if warm:                      # chauffe : la première inférence n'est pas comptée
                backend.process(frame_bgr=image)
                warm = False
            start = time.perf_counter()
            depth_map, _focal = backend.process(frame_bgr=image)
            elapsed += time.perf_counter() - start
            scene = float(np.nanmedian(depth_map))
            depths = {k: depth_of(depth_map, {'box': box}, scene).get('depth')
                      for k, box in enumerate(item['boxes'])}
            per_item[item['path']] = list(misordered(depths, depth_order_pairs(item['boxes'])))
    finally:
        backend.unload()
        clear_model_cache()
    errors = sum(e for e, _n in per_item.values())
    judged = sum(n for _e, n in per_item.values())
    rate = round(errors / judged, 4) if judged else None
    if entries:
        from wama.model_manager.services.eta_estimator import record_run
        record_run(entry.model_key, size=len(entries), unit=IMAGE_UNIT, process_seconds=elapsed)
    if record and rate is not None:
        from wama.common.utils.dataset_formats import annotations_digest
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        # La population : le jeu annoté, les images retenues ET la règle de l'arbitre.
        digest = hashlib.sha256(annotations_digest(ref['annotations']).encode('utf-8'))
        digest.update('\n'.join(item['path'] for item in entries).encode('utf-8'))
        digest.update(f'{DEPTH_ORDER_MIN_HEIGHT}:{DEPTH_ORDER_RATIO}'.encode('utf-8'))
        write_bench_note(
            dict(app=RECALL_APP, object_type=DEPTH_ORDER_OBJECT, object_id=entry.pk,
                 metric=DEPTH_ORDER_METRIC),
            {'model_key': entry.model_key, 'value': rate, 'direction': 'lower',
                      'protocol': DEPTH_ORDER_PROTOCOL, 'reference_sha256': digest.hexdigest(),
                      'reference_name': ref.get('name') or os.path.basename(os.path.dirname(sample)),
                      'detail': {'errors': errors, 'reference_length': judged, 'unit': PAIR_UNIT,
                                 'images': len(entries), 'min_height': DEPTH_ORDER_MIN_HEIGHT,
                                 'ratio': DEPTH_ORDER_RATIO, PER_ITEM_KEY: per_item,
                                 'ms_per_image': round(1000 * elapsed / len(entries), 1)}})
    return {'outputs': judged, 'mean_confidence': None, 'load_s': None,
            'inference_s': round(elapsed, 2), 'saturated': False,
            'ordered': round(1 - rate, 4) if rate is not None else None,
            'ms_per_frame': round(1000 * elapsed / len(entries), 1) if entries else None}


def depth_order_candidates(sample: str) -> list:
    """Les modèles de profondeur installés — l'échantillon ne choisit pas les candidats."""
    return models_for_task(ModelTask.DEPTH_ESTIMATION.value)


# ── Profondeur : les MÈTRES (2026-12-01) — contre une vérité terrain mesurée ─────────────────────────
# Le banc d'ordre ci-dessus ne dit rien de l'échelle ; la mesure par la taille des visages
# (`ROADMAP §17quater`) n'est qu'un arbitre indirect. Celui-ci confronte la carte du modèle à une
# profondeur MESURÉE (laser, lidar : `dataset_formats.DEPTH_READERS`, DIODE et KITTI) avec les deux
# mesures d'usage des bancs publiés : l'erreur relative moyenne (AbsRel) et la part de pixels hors
# d'un facteur 1,25 (δ1 manqué) — PAR BANDE DE DISTANCE, ce qui dit où l'échelle tient et où elle
# s'écrase. Deux lectures : la carte telle que le modèle la rend (les MÈTRES), et la même mise à
# l'échelle médiane de la vérité image par image (la FORME, ce qu'un modèle non métrique peut
# promettre). La mesure rangée est le δ1 manqué en mètres, un TAUX (pixels manqués / pixels
# mesurés) par image : le tirage en lit l'incertitude comme pour les autres bancs.
DEPTH_METRIC_PROTOCOL = 'metric_depth_v1'
DEPTH_METRIC_OBJECT = 'DepthMetricBench'
DEPTH_METRIC_METRIC = 'depth_delta1_missed'
#: Le seuil d'usage des bancs publiés : une profondeur à moins d'un facteur 1,25 de la vraie.
DEPTH_DELTA = 1.25
#: Les bandes de distance (m) — celles de la mesure par les visages, pour se répondre.
DEPTH_BANDS_M = (0, 2, 5, 10, 15, 30, 60, float('inf'))
#: Ce qui compte comme mesuré : au-delà, un laser rend encore une valeur, la carte d'un modèle plus.
DEPTH_RANGE_M = (0.1, 300.0)
PIXEL_UNIT = 'pixel'


def read_depth_reference(sample: str) -> dict:
    """Une référence « profondeur mesurée » : `format` (`dataset_formats.DEPTH_READERS`), `root`
    (le dossier publié, RELATIF au fichier de référence) ; rend la référence avec ses `entries`."""
    import json
    from wama.common.utils.dataset_formats import DEPTH_READERS
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    if ref.get('format') not in DEPTH_READERS:
        raise ValueError(f"{sample} : format inconnu {ref.get('format')!r} ({', '.join(DEPTH_READERS)})")
    root = beside_reference(sample, ref.get('root') or '')
    if not os.path.isdir(root):
        raise ValueError(f"{sample} : dossier introuvable {root}")
    ref['root'] = root
    ref['entries'] = DEPTH_READERS[ref['format']](root)
    return ref


def depth_errors(predicted, truth, valid, *, bands=DEPTH_BANDS_M, delta=DEPTH_DELTA) -> dict:
    """Les erreurs d'UNE carte contre la vérité, sur les pixels valides : par bande de distance
    VRAIE, `{bande: {'n', 'abs_rel', 'missed'}}` (sommes, pour s'additionner sur un corpus) et le
    total sous `'all'`. Une prédiction nulle ou non finie compte comme manquée."""
    import numpy as np
    keep = valid & (truth >= DEPTH_RANGE_M[0]) & (truth <= DEPTH_RANGE_M[1])
    t = truth[keep].astype(np.float64)
    p = predicted[keep].astype(np.float64)
    ok = np.isfinite(p) & (p > 0)
    ratio = np.where(ok, np.maximum(p / t, t / np.where(ok, p, 1.0)), np.inf)
    rel = np.where(ok, np.abs(p - t) / t, 1.0)
    out = {}
    for low, high in zip(bands, bands[1:]):
        inside = (t >= low) & (t < high)
        name = f"{low:g}-{high:g}" if high != float('inf') else f"{low:g}+"
        out[name] = {'n': int(inside.sum()), 'abs_rel': float(rel[inside].sum()),
                     'missed': int((ratio[inside] >= delta).sum())}
    out['all'] = {'n': int(t.size), 'abs_rel': float(rel.sum()), 'missed': int((ratio >= delta).sum())}
    return out


def median_scaled(predicted, truth, valid):
    """La carte mise à l'échelle médiane de la vérité (la FORME seule) — ce qu'on peut attendre
    d'un modèle qui ne mesure pas en mètres."""
    import numpy as np
    keep = valid & np.isfinite(predicted) & (predicted > 0)
    if not keep.any():
        return predicted
    return predicted * float(np.median(truth[keep]) / np.median(predicted[keep]))


def _summed(per_image: list) -> dict:
    """Les sommes d'erreurs de plusieurs images, rendues en moyennes : `{bande: {'pixels',
    'abs_rel', 'delta1'}}` (δ1 = part de pixels à moins d'un facteur 1,25)."""
    total = {}
    for errors in per_image:
        for band, e in errors.items():
            acc = total.setdefault(band, {'n': 0, 'abs_rel': 0.0, 'missed': 0})
            for k in acc:
                acc[k] += e[k]
    return {band: {'pixels': e['n'], 'abs_rel': round(e['abs_rel'] / e['n'], 4) if e['n'] else None,
                   'delta1': round(1 - e['missed'] / e['n'], 4) if e['n'] else None}
            for band, e in total.items()}


def _bench_depth_metric(entry: AIModel, sample: str, *, record: bool = False, limit: int = 0,
                        **_) -> dict:
    """L'erreur en MÈTRES d'UN modèle de profondeur contre une vérité mesurée (cf.
    `DEPTH_METRIC_PROTOCOL`)."""
    import hashlib

    import cv2

    from wama.common.backends.depth_engine import METRIC_CAPABILITY, clear_model_cache
    from wama.common.backends.manager import backend_instance_for_key
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.dataset_formats import read_depth_map

    if gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement d'un modèle de profondeur refusé")
    ref = read_depth_reference(sample)
    if record:
        keep_other_set(entry, DEPTH_METRIC_OBJECT, DEPTH_METRIC_METRIC, ref.get('name'))
    entries = _sampled(ref['entries'], limit)
    backend = backend_instance_for_key(entry.model_key)
    backend.load()
    metric_errors, shape_errors, per_item, by_group = [], [], {}, {}
    elapsed, warm = 0.0, True
    try:
        for item in entries:
            image = cv2.imread(os.path.join(ref['root'], item['path']))
            if image is None:
                raise ValueError(f"image illisible : {item['path']}")
            truth, valid = read_depth_map(item, ref['root'])
            if warm:                      # chauffe : la première inférence n'est pas comptée
                backend.process(frame_bgr=image)
                warm = False
            start = time.perf_counter()
            depth_map, _focal = backend.process(frame_bgr=image)
            elapsed += time.perf_counter() - start
            if depth_map.shape != truth.shape:
                depth_map = cv2.resize(depth_map, (truth.shape[1], truth.shape[0]),
                                       interpolation=cv2.INTER_LINEAR)
            metres = depth_errors(depth_map, truth, valid)
            metric_errors.append(metres)
            shape_errors.append(depth_errors(median_scaled(depth_map, truth, valid), truth, valid))
            by_group.setdefault(item.get('group') or '', []).append(metres)
            per_item[item['path']] = [metres['all']['missed'], metres['all']['n']]
    finally:
        backend.unload()
        clear_model_cache()
    metric, shape = _summed(metric_errors), _summed(shape_errors)
    groups = {name: _summed(rows)['all'] for name, rows in by_group.items()}
    missed = sum(m for m, _n in per_item.values())
    judged = sum(n for _m, n in per_item.values())
    rate = round(missed / judged, 4) if judged else None
    if entries:
        from wama.model_manager.services.eta_estimator import record_run
        record_run(entry.model_key, size=len(entries), unit=IMAGE_UNIT, process_seconds=elapsed)
    if record and rate is not None:
        from wama.model_manager.services.internal_quality import PER_ITEM_KEY
        # La population : le jeu publié (ses fichiers de vérité), les images retenues, la règle.
        digest = hashlib.sha256('\n'.join(f"{i['path']}:{i['depth']}" for i in entries).encode('utf-8'))
        digest.update(f'{ref["format"]}:{DEPTH_DELTA}:{DEPTH_RANGE_M}'.encode('utf-8'))
        write_bench_note(
            dict(app=RECALL_APP, object_type=DEPTH_METRIC_OBJECT, object_id=entry.pk,
                 metric=DEPTH_METRIC_METRIC),
            {'model_key': entry.model_key, 'value': rate, 'direction': 'lower',
                      'protocol': DEPTH_METRIC_PROTOCOL, 'reference_sha256': digest.hexdigest(),
                      'reference_name': ref.get('name') or os.path.basename(os.path.dirname(sample)),
                      'detail': {'errors': missed, 'reference_length': judged, 'unit': PIXEL_UNIT,
                                 # Ce que la mesure départage : un tirage qui exige des mètres la
                                 # lit, un tirage libre lit l'ordre (`_internal_values`).
                                 'requirement': METRIC_CAPABILITY,
                                 'images': len(entries), 'metres': metric, 'shape': shape,
                                 'groups': groups, PER_ITEM_KEY: per_item,
                                 'ms_per_image': round(1000 * elapsed / len(entries), 1)}})
    return {'outputs': len(entries), 'mean_confidence': None, 'load_s': None,
            'inference_s': round(elapsed, 2), 'saturated': False,
            'metres': metric, 'shape': shape, 'groups': groups,
            'ms_per_frame': round(1000 * elapsed / len(entries), 1) if entries else None}


# ── LECTURE de documents : les TESTS d'une page (2026-12-05, fr-bench-pdf2md) ────────────────────
# Un modèle d'OCR lit chaque page d'un banc publié (`dataset_formats.OCR_READERS`) comme le Reader
# la lit — la porte commune, le contrat OCR (`run_contract` : page redressée, réglages par leur nom),
# puis le texte que le Reader GARDE (`ocr_markup.read_text`). Ce texte est jugé par le CORRECTEUR
# PUBLIÉ du banc, vendorisé tel quel à son commit (librairie `benchpdf2md`) : nos scores se lisent à
# côté du classement publié, et aucun jugement n'est réécrit ici. La note du banc est la part de
# tests réussis hors test de page non vide (`baseline`) ; par catégorie de test, la même part.
# ⚠ Ce n'est PAS le chemin court du Reader : un PDF qui porte son texte est lu sans modèle
# (`reader.tasks._try_direct_extraction`) — ici, chaque page passe par le modèle mesuré.
# La mesure rangée (`--record`) est la part de tests MANQUÉS, page par page ; le temps n'entre dans
# la boucle d'ETA qu'avec elle — le curseur rapide/qualité du Reader le lit, et un banc ne change
# pas le tirage sans qu'on l'ait décidé.
OCR_TESTS_PROTOCOL = 'pdf_page_tests_v1'
OCR_TESTS_OBJECT = 'OcrTestsBench'
OCR_TESTS_METRIC = 'ocr_tests_failed'
#: Le correcteur publié : librairie vendorisée (`manifests/libraries/benchpdf2md.json`) et son module.
OCR_SCORER_ENGINE, OCR_SCORER_MODULE = 'benchpdf2md', 'benchpdf2md.bench_tests.benchmark_tsts'
#: Le test qui ne compte pas dans la note (`run_benchmark.py` du banc : `df.type != "baseline"`).
OCR_BASELINE = 'baseline'
PAGE_UNIT = 'page'


def ocr_scorer():
    """Le module du correcteur publié — absent tant que sa librairie n'est pas installée par la route."""
    from wama.common.manifests.builtin.library import import_vendored
    try:
        return import_vendored(OCR_SCORER_ENGINE, OCR_SCORER_MODULE)
    except ImportError as exc:
        raise RuntimeError(f"correcteur du banc absent ({exc}) — manage.py install_library "
                           f"{OCR_SCORER_ENGINE}") from exc


def read_ocr_reference(sample: str) -> dict:
    """Une référence « tests par page » : `format` (`dataset_formats.OCR_READERS`), `root` (le dossier
    publié, RELATIF au fichier de référence) et, facultatifs, `groups` — les catégories retenues (une
    sous-partie déclarée du jeu, pas un filtre de ligne de commande) — et `families` — `{famille:
    [catégories]}`, les catégories du jeu qui mesurent un TYPE DE PAGE (la valeur qu'un tirage
    demande en `benchmark_family`, cf. `common/services/page_kind.py`) : le nom des catégories est
    celui du jeu publié, la correspondance est donc une donnée de la référence, jamais du code. Rend la référence avec ses `entries`."""
    import json
    from wama.common.utils.dataset_formats import OCR_READERS
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    if ref.get('format') not in OCR_READERS:
        raise ValueError(f"{sample} : format inconnu {ref.get('format')!r} ({', '.join(OCR_READERS)})")
    root = beside_reference(sample, ref.get('root') or '')
    if not os.path.isdir(root):
        raise ValueError(f"{sample} : dossier introuvable {root}")
    entries = OCR_READERS[ref['format']](root)
    if ref.get('groups'):
        entries = [e for e in entries if e['group'] in ref['groups']]
    ref['root'], ref['entries'] = root, entries
    return ref


def score_page(scorer, tests: list, text: str) -> list:
    """`[(test, réussi)]` d'une page : ses tests, plus le test de page non vide que le banc ajoute à
    chacune (`run_benchmark.py`), jugés par le correcteur publié sur `text`."""
    if not tests:
        return []
    judged = [scorer.load_single_test(row) for row in tests]
    first = tests[0]
    judged.append(scorer.BaselineTest(pdf=first['pdf'], page=first['page'],
                                      id=f"{first['pdf']}-{OCR_BASELINE}", type=OCR_BASELINE,
                                      category=OCR_BASELINE))
    found = []
    for test in judged:
        # Un texte que le correcteur publié refuse de lire (`html_to_markdown` : « binary data
        # detected », des octets sortis du modèle) ÉCHOUE ses tests : vécu le 2026-12-06, une seule page
        # de chandra a fait perdre au modèle les 144 de son passage, mesurées en 30 minutes.
        try:
            passed = bool(test.run(text or '')[0])
        except ValueError as error:
            logger.warning("[bench] %s : texte illisible pour le correcteur (%s) — test échoué",
                           getattr(test, 'id', '?'), error)
            passed = False
        found.append((test, passed))
    return found


def ocr_scores(judged: list) -> dict:
    """Les parts de tests réussis : `all` (hors page non vide, la note du banc), par catégorie de
    test (`category`, `baseline` compris, comme le banc les publie) — `{nom: {'tests', 'passed',
    'rate'}}`."""
    rows = {}
    for test, passed in judged:
        for name in ((test.category or 'uncategorised'),) + (() if test.type == OCR_BASELINE else ('all',)):
            acc = rows.setdefault(name, {'tests': 0, 'passed': 0})
            acc['tests'] += 1
            acc['passed'] += int(passed)
    return {name: {**acc, 'rate': round(acc['passed'] / acc['tests'], 4)} for name, acc in rows.items()}


def page_families(ref: dict, entries: list) -> dict:
    """`{famille: [chemins des pages]}` des pages mesurées dont la catégorie appartient à une famille
    que la référence déclare (`families`, cf. `read_ocr_reference`) ; {} sans déclaration. Rangé au
    détail de la mesure (`internal_quality.FAMILIES_KEY`) : la sélection lit la mesure de la famille
    demandée (`select_model(benchmark_family=…)`, 2026-12-06 — le type de page d'un document choisit
    le lecteur qui le lit le mieux)."""
    found = {}
    for family, groups in (ref.get('families') or {}).items():
        paths = sorted(e['path'] for e in entries if e['group'] in set(groups or ()))
        if paths:
            found[family] = paths
    return found


def runnable_for_task(task: str, *, secondary: bool = False) -> list:
    """Les modèles de `task` que le banc peut faire tourner : installés en local, et ceux servis par
    un fournisseur (rien à télécharger — leur accès se règle par compte, `--user`). Une règle, lue par
    les candidats de l'OCR, de la traduction et des modèles nommés en tâche secondaire (revérification
    du 2026-12-20 : elle était écrite trois fois)."""
    from wama.model_manager.models import EXECUTION_CLOUD
    return [m for m in models_for_task(task, installed_only=False, secondary=secondary)
            if m.is_downloaded or m.execution == EXECUTION_CLOUD]


def ocr_candidates(sample: str) -> list:
    """Les modèles d'OCR du catalogue que le banc peut faire tourner (`runnable_for_task`)."""
    return runnable_for_task(ModelTask.OCR.value)


def _bench_ocr(entry: AIModel, sample: str, *, record: bool = False, limit: int = 0, user=None,
               mode: str = 'auto', language: str = 'fr', keep_texts: bool = False, deadline=None,
               **_) -> dict:
    """Les tests d'un banc de lecture passés par UN modèle d'OCR (cf. `OCR_TESTS_PROTOCOL`).
    `user` : le compte dont la clé et le profil de confidentialité servent un modèle distant.
    `keep_texts` : rend aussi le texte lu de chaque page (pour combiner deux lecteurs après coup).
    `deadline` : l'échéance de la nuit (`STOPS_AT_DEADLINE`) — une page ne part que si elle finirait avant
    (la durée de la précédente) ; les autres attendent la nuit suivante, comme celles qu'une panne laisse."""
    import hashlib

    from wama.common.backends.manager import backend_instance_for_key, run_contract
    from wama.common.backends.ocr_markup import read_text
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.model_manager.models import EXECUTION_CLOUD

    remote = entry.execution == EXECUTION_CLOUD
    if not remote and gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement d'un modèle d'OCR refusé")
    scorer = ocr_scorer()
    ref = read_ocr_reference(sample)
    if record:
        keep_other_set(entry, OCR_TESTS_OBJECT, OCR_TESTS_METRIC, ref.get('name'))
    entries = _sampled(ref['entries'], limit)
    backend = backend_instance_for_key(entry.model_key, user=user, task=ModelTask.OCR.value)
    judged, per_item, texts, failures, elapsed = [], {}, {}, {}, 0.0
    raws, seconds = {}, {}
    by_path = {item['path']: item for item in entries}
    # Les pages déjà lues par un passage que sa source a interrompu ne se relisent pas (`pending_passes`).
    from .pending_passes import PendingPass, file_fingerprint, fingerprint
    prints = {path: fingerprint(path, file_fingerprint(os.path.join(ref['root'], path)), mode, language)
              for path in by_path} if record else {}
    pending = PendingPass(OCR_TESTS_PROTOCOL, entry.model_key, ref.get('name') or sample) if record else None
    resumed = pending.answered(prints) if pending else {}
    for path, kept_page in resumed.items():
        raws[path], seconds[path] = kept_page['answer']['raw'], kept_page['seconds']
    to_read = [path for path in by_path if path not in resumed]

    def attempt(path):
        start, held_back = time.perf_counter(), time_waited()
        try:
            raws[path] = run_contract(backend, work_file=os.path.join(ref['root'], path),
                                      mode=mode, language=language)
            failures.pop(path, None)
        except Exception as exc:              # une page illisible est un résultat : elle échoue ses tests
            raws[path], failures[path] = '', f"{type(exc).__name__}: {exc}"[:300]
        seconds[path] = time.perf_counter() - start - (time_waited() - held_back)
        if pending and path not in failures:
            pending.keep(path, prints[path], {'raw': raws[path] or ''}, seconds[path])

    from wama.common.utils.network_retry import ends_after, retry_rounds
    stopped = set()
    try:
        for index, path in enumerate(to_read):
            if ends_after(deadline, seconds[to_read[index - 1]] if index else 0):
                stopped = set(to_read[index:])
                break
            attempt(path)
        # Une page tombée sur une PANNE passagère (un lecteur distant saturé ou injoignable) se REFAIT
        # en fin de passe, avant la note — la règle de toute évaluation (`network_retry.retry_rounds`,
        # décision 3 de Fabien du 2026-12-25 : « n'importe quelle évaluation de n'importe quel type »).
        taken_up = retry_rounds([path for path in to_read if path not in stopped], attempt,
                                lambda path: failures.get(path, ''), label=entry.model_key,
                                deadline=deadline)
    finally:
        unload = getattr(backend, 'unload', None)
        if callable(unload):
            unload()
    # Une page restée en PANNE du lecteur distant après tous les tours, ou que WAMA n'a pas envoyée
    # (`held` : le plafond du jour de la clé, gardé aux échanges), n'a pas été lue : elle n'est ni notée
    # ni chronométrée — la règle de la traduction (relecture à neuf du 2026-12-26 : ces pages comptaient
    # comme du texte vide dans le score affiché). De même une page que l'échéance de la nuit a laissée.
    held = set(taken_up['held']) | stopped | (set(taken_up['left']) - set(taken_up['unavailable']))
    unavailable = list(taken_up['unavailable']) + sorted(held)
    lost = set(unavailable)
    # Le temps d'une page : sa DERNIÈRE tentative — une panne refaite ne paie pas la vitesse du modèle.
    elapsed = sum(s for path, s in seconds.items() if path not in lost)
    for item in entries:
        if item['path'] in lost:
            continue
        text = read_text(raws.get(item['path']) or '')
        page = score_page(scorer, item['tests'], text)
        judged += page
        counted = [passed for test, passed in page if test.type != OCR_BASELINE]
        per_item[item['path']] = [len(counted) - sum(counted), len(counted)]
        if keep_texts:
            texts[item['path']] = text
    scores = ocr_scores(judged)
    failed = sum(f for f, _n in per_item.values())
    counted = sum(n for _f, n in per_item.values())
    rate = round(failed / counted, 4) if counted else None
    groups = {}
    for item in entries:
        if item['path'] in lost:
            continue
        f, n = per_item[item['path']]
        acc = groups.setdefault(item['group'], [0, 0])
        acc[0] += n - f
        acc[1] += n
    groups = {g: {'tests': n, 'passed': p, 'rate': round(p / n, 4) if n else None}
              for g, (p, n) in groups.items()}
    families = page_families(ref, entries)
    # Une page restée en PANNE du lecteur distant après tous les tours n'a pas été lue : la note ne se
    # range pas, celle d'avant reste — seuls ses échecs gardés s'enrichissent (Fabien, 2026-12-26 :
    # « si fournisseur en cause, on ne range pas la note », la règle de la traduction) — même quand plus
    # aucune page n'a été lue.
    if record and (rate is not None or unavailable):
        from wama.common.models import ResultEvaluation
        from wama.model_manager.services.eta_estimator import record_run
        from wama.model_manager.services.internal_quality import (FAMILIES_KEY, PER_ITEM_KEY,
                                                                   fold_failed_attempts)
        note_rows = dict(app=RECALL_APP, object_type=OCR_TESTS_OBJECT, object_id=entry.pk,
                         metric=OCR_TESTS_METRIC)
        # Les échecs de lecture se CUMULENT d'une mesure à l'autre, par catégorie de page — la règle de
        # la traduction (`fold_failed_attempts`) : la note remplacée ne les efface pas.
        kept_detail = ResultEvaluation.objects.filter(**note_rows).values_list('detail', flat=True).first()
        pending.reload()
        kept_failures = (pending.failures if kept_detail is None
                         else kept_detail.get(FAILED_ATTEMPTS_KEY))
        group_of = {item['path']: item['group'] for item in entries}
        measured, attempts = {}, _attempts_of_the_day(taken_up, resumed, failures)
        for item in entries:
            # Une page que WAMA n'a jamais envoyée n'est pas mesurée ; une page reprise et déjà comptée non plus.
            if ((item['path'] not in held or attempts.get(item['path']))
                    and not (resumed.get(item['path']) or {}).get('counted')):
                measured[item['group']] = measured.get(item['group'], 0) + 1
        tried = fold_failed_attempts(
            kept_failures, {f"{group_of[p]}/{p}": n for p, n in attempts.items()},
            {f"{group_of[p]}/{p}" for p in failures}, measured,
            provider={f"{group_of[p]}/{p}": n for p, n in taken_up['provider'].items()},
            unavailable={f"{group_of[p]}/{p}" for p in unavailable})
    if record and unavailable:
        # Sans note en place (un modèle jamais mesuré), rien ne se range : les échecs attendent la
        # première note avec les pages déjà lues, que la relance ne relit pas (`pending_passes`).
        if kept_detail is not None:
            ResultEvaluation.objects.filter(**note_rows).update(
                detail=dict(kept_detail, **{FAILED_ATTEMPTS_KEY: tried}))
        pending.count([path for path in by_path if path not in lost],
                      failures=tried if kept_detail is None else None)
    elif record and rate is not None:
        # La population : les pages retenues et leurs tests, le correcteur (commit), les réglages.
        digest = hashlib.sha256('\n'.join(f"{i['path']}:{len(i['tests'])}" for i in entries).encode('utf-8'))
        digest.update(f'{ref["format"]}:{OCR_SCORER_ENGINE}:{mode}:{language}'.encode('utf-8'))
        write_bench_note(
            note_rows,
            {'model_key': entry.model_key, 'value': rate, 'direction': 'lower',
                      'protocol': OCR_TESTS_PROTOCOL, 'reference_sha256': digest.hexdigest(),
                      'reference_name': ref.get('name') or os.path.basename(os.path.dirname(sample)),
                      'detail': {'errors': failed, 'reference_length': counted, 'unit': 'test',
                                 'pages': len(entries), 'scores': scores, 'groups': groups,
                                 'failures': len(failures), PER_ITEM_KEY: per_item,
                                 FAMILIES_KEY: families, FAILED_ATTEMPTS_KEY: tried,
                                 'ms_per_page': round(1000 * elapsed / len(entries), 1),
                                 **({ANSWERED_FROM_KEY: min(kept_page['at'] for kept_page in resumed.values())}
                                    if resumed else {})}})
        pending.drop(by_path)
        record_run(entry.model_key, size=len(entries), unit=PAGE_UNIT, process_seconds=elapsed)
    out = {'outputs': len(entries), 'mean_confidence': None, 'load_s': None,
           'inference_s': round(elapsed, 2), 'saturated': False, 'scores': scores, 'groups': groups,
           'failures': failures, 'per_item': per_item,
           'retried': len(taken_up['retried']), 'recovered': len(taken_up['recovered']),
           'failed_attempts': sum(taken_up['attempts'].values()),
           'provider_attempts': sum(taken_up['provider'].values()), 'unavailable': unavailable,
           'held': len(held), 'stopped': len(stopped), 'resumed': len(resumed), 'unfinished': len(lost),
           'waiting': sum(1 for path in by_path if path in pending.items) if record and lost else 0,
           'rounds': taken_up['rounds'],
           's_per_page': round(elapsed / (len(entries) - len(lost)), 2) if len(entries) > len(lost) else None}
    if keep_texts:
        out['texts'] = texts
    return out


# ── TRADUCTION : des phrases traduites, arbitre = la traduction publiée (2026-12-20, FLORES+) ─────────
# Décision de Fabien du 2026-12-20 (« oui pour la tâche translation et FLORES+ ») : un modèle traduit
# chaque phrase d'une paire déclarée par la référence COMME WAMA traduit — le service commun
# (`TranslatorService`, la clé du modèle désignée, le compte qui sert un modèle distant), sans cache —
# et la traduction est jugée contre celle du jeu par chrF (`sacrebleu`, sa mise en œuvre de
# référence). L'item est la PHRASE : son écart `100 − chrF` sur 100, donc une échelle « plus bas est
# mieux » comme celle de l'OCR (`internal_quality`, `errors / reference_length`) ; le chrF du corpus,
# le chiffre que les publications donnent, voyage au détail par paire. Les paires et les langues sont
# des DONNÉES de la référence (`pairs`, `files`) : en mesurer une de plus n'est pas du code.
TRANSLATION_PROTOCOL = 'sentence_chrf_v1'
TRANSLATION_OBJECT = 'TranslationBench'
TRANSLATION_METRIC = 'translation_chrf_gap'
#: La librairie qui calcule chrF — déclarée par la route le 2026-12-21 (`manifests/libraries/
#: sacrebleu.json`, rôle `tooling` ; `WAMA_QUALITE §10.13`, « La TRADUCTION, tâche mesurée »).
TRANSLATION_SCORER = 'sacrebleu'
#: L'unité du temps appris : le caractère du texte source, comme une synthèse vocale.
TRANSLATION_UNIT = 'char'
#: La FAMILLE de la note (`internal_quality.FAMILIES_KEY`), celle que la tâche déclare
#: (`measures.TASK_FAMILIES`). Une note d'une seule famille ne classe que les tirages de cette famille
#: (décision B1 du 2026-12-21, celle du banc du code) — tout tirage de la traduction la demande
#: (`select_model`), l'assistant non : sans elle, deux modèles de conversation mesurés sur les mêmes
#: phrases auraient été classés à l'assistant par leur traduction.
TRANSLATION_FAMILY = TASK_FAMILIES[ModelTask.TRANSLATION.value]
#: La clé de la note qui GARDE les échecs d'une mesure, par paire (domicile : `internal_quality`, où
#: vivent les clés du détail d'une note, et sa lecture `evaluation_failures`).
from .internal_quality import FAILED_ATTEMPTS_KEY, write_bench_note  # noqa: E402


def read_translation_reference(sample: str) -> dict:
    """Une référence de traduction : `format` (`dataset_formats.TRANSLATION_READERS`), `root` (le
    dossier publié, relatif au fichier de référence), `files` — `{langue ISO 639-1: fichier sous
    root}` — et `pairs` — `[[source, cible], …]`, les langues de `files`. Rend la référence avec ses
    `entries` : une par phrase et par paire, `{'path': '<paire>/<id>', 'group': '<paire>', 'source',
    'reference', 'source_lang', 'target_lang'}`, `<paire>` étant `pair_group` (`fr-FR` → `fr-en`)
    — seules les phrases présentes dans les deux langues. Deux paires de même nom (`pt-BR` et
    `pt-PT` vers `en`) se refusent : leurs phrases se confondraient."""
    import json
    from wama.common.utils.dataset_formats import TRANSLATION_READERS
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    if ref.get('format') not in TRANSLATION_READERS:
        raise ValueError(f"{sample} : format inconnu {ref.get('format')!r} "
                         f"({', '.join(TRANSLATION_READERS)})")
    root = beside_reference(sample, ref.get('root') or '')
    files = ref.get('files') or {}
    pairs = [tuple(p) for p in ref.get('pairs') or []]
    unknown = sorted({lang for pair in pairs for lang in pair} - set(files))
    if not pairs or unknown:
        raise ValueError(f"{sample} : paires absentes ou langues sans fichier ({unknown})")
    names = [pair_group(source, target) for source, target in pairs]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise ValueError(f"{sample} : paires de même nom ({', '.join(twice)}) — leurs phrases "
                         f"se confondraient")
    read = TRANSLATION_READERS[ref['format']]
    texts = {lang: read(os.path.join(root, files[lang])) for lang in {l for p in pairs for l in p}}
    entries = []
    for source, target in pairs:
        group = pair_group(source, target)
        entries += [{'path': f'{group}/{sid}', 'group': group, 'source': text,
                     'reference': texts[target][sid], 'source_lang': source, 'target_lang': target}
                    for sid, text in sorted(texts[source].items()) if sid in texts[target]]
    ref['root'], ref['pairs'], ref['entries'] = root, pairs, entries
    return ref


def pair_group(source, target) -> str:
    """Le nom d'une paire de la référence : celui que le tirage d'une traduction demande
    (`measures.translation_group`), ou `<source>-<cible>` tel quel pour une paire qu'il ne nomme pas.
    UN nom partout — phrases, échantillon, paires déclarées, filtre `--pairs` (relecture du
    2026-12-25 : l'échantillon et le filtre gardaient la graphie brute, vides en silence pour une
    clé comme `zh-CN`)."""
    return translation_group(source, target) or f'{source}-{target}'


def sampled_by_pair(entries: list, pairs: list, limit: int) -> list:
    """L'échantillon régulier (`_sampled`) pris DANS chaque paire, `limit` étant le total : autant de
    phrases par sens — un total lu par une mesure rangée se rejoue donc à l'identique (`replay_options`)."""
    if not limit:
        return entries
    each = max(1, limit // len(pairs))
    return [e for source, target in pairs
            for e in _sampled([x for x in entries if x['group'] == pair_group(source, target)], each)]


def translation_candidates(sample: str) -> list:
    """Les modèles dont la TÂCHE est la traduction : installés, ou servis par un fournisseur. Un modèle
    de conversation, qui l'exerce en secondaire, entre par son nom (`run_bench(models=…)`)."""
    return runnable_for_task(ModelTask.TRANSLATION.value)


def _bench_translation(entry: AIModel, sample: str, *, record: bool = False, limit: int = 0,
                       user=None, pairs=(), deadline=None, alone=False, **_) -> dict:
    """Les phrases d'une référence de traduction passées par UN modèle (cf. `TRANSLATION_PROTOCOL`).
    `user` : le compte dont la clé et le profil de confidentialité servent un modèle distant. Une
    phrase refusée ou en erreur est un résultat : une traduction vide, donc un chrF nul.
    `pairs` (2026-12-23, Fabien : « pourquoi faire passer toutes les langues d'un coup ? ») : les
    seuls sens mesurés (`['en-de', …]`) — une mesure par langue, qui se reprend langue par langue.
    RANGÉE depuis le 2026-12-24 (Fabien : un rapport « qui se complète au fur et à mesure des
    traductions ») : la note du modèle se COMPLÈTE paire par paire (`_merged_translation_line`) ;
    sa population est l'ensemble des phrases mesurées, donc deux modèles ne se comparent que sur les
    mêmes paires (`internal_quality`, une population = une empreinte).
    `alone` : ce modèle et lui seul, sans passer à son jumeau — ce qui s'apprend de lui (`_clock`) est à lui.
    `deadline` : l'échéance de la nuit (`STOPS_AT_DEADLINE`) — une phrase ne part que si elle finirait
    avant (la durée de la précédente) ; les autres attendent la nuit suivante. Une PREMIÈRE note arrêtée
    ainsi ne range aucune paire : le modèle ne serait plus dû, et ses paires seules deviendraient celles
    que tous ont en commun (`translation_pairs_in_common`)."""
    import hashlib

    from sacrebleu.metrics import CHRF
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.translator import TranslatorService
    from wama.model_manager.models import EXECUTION_CLOUD

    # Comme l'OCR : un modèle LOCAL se charge sur la carte, refusé EN LE DISANT sous
    # `WAMA_GPU_SAFE_MODE` (revérification du 2026-12-20 : seul banc local qui ne le lisait pas).
    if entry.execution != EXECUTION_CLOUD and gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement d'un modèle de traduction refusé")
    if record and limit:
        raise ValueError("une note de traduction rangée porte des paires ENTIÈRES (elle se complète "
                         "paire par paire) : ranger sans --limit, ou mesurer un échantillon sans --record")
    ref = read_translation_reference(sample)
    # Les paires de la RÉFÉRENCE, avant que `pairs` ne la restreigne : la note dit ce qui lui reste.
    ref['pairs_declared'] = sorted(pair_group(s, t) for s, t in ref['pairs'])
    # L'ordre DÉCLARÉ des phrases (paires, puis fichier) : l'empreinte de la population les suit, comme
    # avant la note complétée paire par paire — mêmes phrases, même empreinte qu'une note d'avant.
    declared_order = {e['path']: i for i, e in enumerate(ref['entries'])}
    whole = dict(ref)
    if record:
        kept = _translation_line_kept(entry, ref)
        if kept is None:
            keep_other_set(entry, TRANSLATION_OBJECT, TRANSLATION_METRIC, ref.get('name'))
    if pairs:
        wanted = {str(p).strip() for p in pairs}
        unknown = wanted - {pair_group(s, t) for s, t in ref['pairs']}
        if unknown:
            raise ValueError(f"{sample} : paires absentes de la référence ({', '.join(sorted(unknown))})")
        ref['pairs'] = [(s, t) for s, t in ref['pairs'] if pair_group(s, t) in wanted]
        ref['entries'] = [e for e in ref['entries'] if e['group'] in wanted]
    entries = sampled_by_pair(ref['entries'], ref['pairs'], limit)
    # Un banc qui RANGE mesure SA ligne ; sans ranger, un modèle choisi passe au même modèle servi
    # ailleurs quand sa source refuse (2026-12-23, les vagues ILaaS → Albert de Fabien), et
    # `served_by` dit qui a traduit quoi.
    service = TranslatorService(model=entry.model_key, user=user, use_cache=False, twins=not (record or alone))
    chrf = CHRF()
    per_item, failures, by_pair, chars, served_by = {}, {}, {}, 0, {}
    # La durée de la réponse RETENUE de chaque phrase (relecture du 2026-12-25) : une tentative
    # tombée en panne puis refaite ne compte pas — sinon la vitesse apprise du modèle (`record_run`,
    # `ms_per_sentence`, l'axe rapide/qualité du tirage) paierait les pannes du fournisseur.
    # Une phrase en panne à TOUS les tours n'a pas de résultat : sa paire ne se range pas (ci-dessous),
    # et ni sa durée ni ses caractères n'entrent dans la vitesse apprise (2026-12-26).
    seconds = {}

    def attempt(item):
        start, held_back = time.perf_counter(), time_waited()
        try:
            res = service.translate(item['source'], item['source_lang'], item['target_lang'])
        except Exception as exc:
            res = {'ok': False, 'error': f"{type(exc).__name__}: {exc}"}
        seconds[item['path']] = time.perf_counter() - start - (time_waited() - held_back)
        if pending and (res.get('ok') or replied(str(res.get('error') or ''))):
            pending.keep(item['path'], prints[item['path']],
                         {k: v for k, v in res.items() if k in ('ok', 'text', 'model', 'error')},
                         seconds[item['path']])
        return res

    # Les phrases déjà traduites par un passage que sa source a interrompu ne se refont pas : la paire
    # finit au fil des jours d'une source à plafond (Fabien, 2026-12-26 ; `pending_passes`).
    from wama.common.utils.network_retry import ends_after, replied
    from wama.common.utils.translator import PROMPT_VERSION

    from .pending_passes import PendingPass, fingerprint
    prints = {item['path']: fingerprint(item['source'], item['source_lang'], item['target_lang'],
                                        PROMPT_VERSION) for item in entries}
    pending = PendingPass(TRANSLATION_PROTOCOL, entry.model_key, ref.get('name') or sample) if record else None
    resumed = pending.answered(prints) if pending else {}
    answers = {path: kept_answer['answer'] for path, kept_answer in resumed.items()}
    seconds.update({path: kept_answer['seconds'] for path, kept_answer in resumed.items()})
    to_ask = [item for item in entries if item['path'] not in resumed]
    stopped = set()
    for index, item in enumerate(to_ask):
        if ends_after(deadline, seconds[to_ask[index - 1]['path']] if index else 0):
            stopped = {left['path'] for left in to_ask[index:]}
            break
        answers[item['path']] = attempt(item)
    # Les phrases tombées sur une PANNE du fournisseur (503, limite de débit, délai) se REFONT avant
    # que la note se calcule (Fabien, 2026-12-25 : « refais les phrases en échec avant de ranger la
    # note ») — une panne n'est pas une traduction ratée. Par tours espacés, en fin de passage : une
    # panne dure des minutes (168 phrases de suite pour gemma-4-31b en-zh le 25/12), une reprise
    # immédiate tomberait dedans. Les attentes sont celles d'un corpus appelé élément par élément
    # (`network_retry.RATE_LIMIT_WAITS_S`), la panne reconnue par la règle commune
    # (`transient_text_reason`). Ce que le MODÈLE a rendu — un refus, une réponse vide — reste un
    # résultat : il n'est pas refait — une boucle coupée par Ollama non plus, bien qu'elle arrive en
    # « HTTP 500 » (`network_retry.MODEL_ANSWER_SIGNATURES`, 2026-12-25). La reprise est la brique
    # COMMUNE de tout WAMA (`network_retry.retry_rounds`, même jour), son nombre de tours le réglage
    # « Échecs passagers : relances automatiques » de la page « Seuils et limites ».
    from wama.common.utils.network_retry import retry_rounds
    by_path = {item['path']: item for item in entries}

    def retake(path):
        answers[path] = attempt(by_path[path])

    def failure_of(path):
        res = answers[path]
        return '' if res.get('ok') else str(res.get('error') or 'échec sans message')
    taken_up = retry_rounds([item['path'] for item in to_ask if item['path'] not in stopped], retake,
                            failure_of, label=entry.model_key, deadline=deadline)
    retried, recovered = taken_up['retried'], len(taken_up['recovered'])
    # Une paire dont une phrase est restée en PANNE du fournisseur après tous les tours ne se range
    # pas (Fabien, 2026-12-26 : « si fournisseur en cause, on ne range pas la note […] on signale
    # simplement et on soumet à la relance ») : la panne n'est pas une traduction ratée, et le chrF du
    # corpus d'une paire ne se calcule que sur toutes ses phrases. La mesure rangée d'avant de la paire
    # reste ; ses échecs, eux, se gardent (la disponibilité de la source, `fold_failed_attempts`).
    # Une phrase que WAMA n'a pas envoyée (`held`, le plafond du jour de la clé gardé aux échanges) n'a
    # pas de résultat non plus : sa paire ne se range pas, mais elle n'est ni mesurée ni comptée à la
    # source — l'appel n'est pas parti (relecture à neuf du 2026-12-26). De même une phrase que
    # l'échéance de la nuit a laissée (2026-12-28).
    held = set(taken_up['held']) | stopped | (set(taken_up['left']) - set(taken_up['unavailable']))
    lasting = list(taken_up['unavailable']) + sorted(held)
    unranged = {}
    for path in lasting:
        unranged[by_path[path]['group']] = unranged.get(by_path[path]['group'], 0) + 1
    # Seulement quand la passe s'est ARRÊTÉE, ou doit finir sa nuit : de jour, une panne du fournisseur ne
    # retient que sa paire (`task_skeleton.TurnToGive` est l'échéance de tout passage, 2026-12-29).
    bounded = stopped or taken_up['left'] or getattr(deadline, 'until', deadline) is not None
    if bounded and lasting and record and not kept:
        for item in entries:
            unranged.setdefault(item['group'], 0)
    ranged = [item for item in entries if item['group'] not in unranged]
    # Les tentatives en échec du jour ; une phrase en panne PUIS retenue par WAMA a bien été appelée.
    attempts = _attempts_of_the_day(taken_up, resumed, {path: failure_of(path) for path in resumed
                                                        if failure_of(path)})
    counted = {path for path, kept_answer in resumed.items() if kept_answer.get('counted')}
    unranged_items = [item['path'] for item in entries if item['group'] in unranged
                      and (item['path'] not in held or attempts.get(item['path']))]
    elapsed = sum(seconds[item['path']] for item in ranged)
    chars = sum(len(item['source']) for item in ranged)
    for item in entries:
        res = answers.get(item['path'])
        if res is not None and not res.get('ok'):
            failures[item['path']] = str(res.get('error') or '')[:300]
    for item in ranged:
        res = answers[item['path']]
        if res.get('ok'):
            served = res.get('model') or entry.model_key
            served_by[served] = served_by.get(served, 0) + 1
        text = res.get('text') or '' if res.get('ok') else ''
        score = chrf.sentence_score(text, [item['reference']]).score
        per_item[item['path']] = [round(100.0 - score, 3), 100.0]
        pair = by_pair.setdefault(item['group'], {'hypotheses': [], 'references': []})
        pair['hypotheses'].append(text)
        pair['references'].append(item['reference'])
    scores = {group: {'sentences': len(p['hypotheses']),
                      'chrf': round(chrf.corpus_score(p['hypotheses'], [p['references']]).score, 2)}
              for group, p in by_pair.items()}
    gap = sum(e for e, _n in per_item.values())
    length = sum(n for _e, n in per_item.values())
    rate = round(gap / length, 4) if length else None
    note_rows = dict(app=RECALL_APP, object_type=TRANSLATION_OBJECT, object_id=entry.pk,
                     metric=TRANSLATION_METRIC)
    if record:
        # La note et les échecs gardés se relisent MAINTENANT : la mesure a pu durer des heures, et un
        # autre passage du même modèle ranger une autre paire entre-temps (relecture du 2026-12-26).
        kept = _translation_line_kept(entry, whole)
        if kept is None:
            keep_other_set(entry, TRANSLATION_OBJECT, TRANSLATION_METRIC, ref.get('name'))
        pending.reload()
    # Ce qui a RÉPONDU dans les paires non rangées attend la relance (`pending_passes`).
    waiting = [item['path'] for item in entries
               if item['group'] in unranged and item['path'] in pending.items] if record else []
    if record and unranged and rate is None:
        # Rien de rangé (toutes les paires mesurées sont restées en panne) : la note garde ses mesures,
        # seuls ses échecs gardés s'enrichissent de ceux du jour — sans note encore, ils l'attendent.
        from wama.common.models import ResultEvaluation
        line = _merged_translation_line(kept or {FAILED_ATTEMPTS_KEY: pending.failures}, {}, {}, failures,
                                        0.0, ref, attempts=attempts, provider=taken_up['provider'],
                                        unavailable=lasting, unranged_items=unranged_items, counted=counted)
        if kept:
            ResultEvaluation.objects.filter(**note_rows).update(
                detail=dict(kept, **{FAILED_ATTEMPTS_KEY: line[FAILED_ATTEMPTS_KEY]}))
        pending.count(waiting, failures=None if kept else line[FAILED_ATTEMPTS_KEY])
    if record and rate is not None:
        from wama.model_manager.services.eta_estimator import record_run
        from wama.model_manager.services.internal_quality import ITEM_SPACE_KEY, PER_ITEM_KEY
        line = _merged_translation_line(kept or {FAILED_ATTEMPTS_KEY: pending.failures}, per_item, scores,
                                        failures, elapsed, ref,
                                        attempts=attempts, provider=taken_up['provider'],
                                        unavailable=lasting, unranged_items=unranged_items, counted=counted)
        # Une paire finie sur plusieurs jours dit de quand date sa première réponse.
        since = {g: at for g, at in ((kept or {}).get(ANSWERED_FROM_KEY) or {}).items() if g not in scores}
        for path, kept_answer in resumed.items():
            group = by_path[path]['group']
            if group in scores:
                since[group] = min(since.get(group, kept_answer['at']), kept_answer['at'])
        if since:
            line[ANSWERED_FROM_KEY] = dict(sorted(since.items()))
        # Les paires mesurées, avec la mesure d'avant de celles que ce passage REFAIT : ses phrases seront
        # écrasées, l'écart de l'échelle se calcule donc maintenant.
        measured_groups = {group: _pair_before(kept or {}, group) for group in scores}
        # La population : les phrases mesurées dans l'ordre déclaré, le jugement et sa version.
        judge = translation_judge(ref, chrf)
        ordered = sorted(line['per_item'], key=lambda p: (declared_order.get(p, len(declared_order)), p))
        digest = hashlib.sha256('\n'.join(ordered).encode('utf-8'))
        digest.update(judge.encode('utf-8'))
        # L'espace de ses phrases (jeu et juge) : la note se compare au tirage sur les phrases communes.
        space = translation_item_space(ref.get('name') or '', judge)
        # Des phrases REPRISES d'une note qui déclarait un AUTRE espace (un autre juge : une autre
        # version de sacrebleu) ne se comparent pas aux phrases du jour : la note complétée ne déclare
        # plus d'espace et retombe sur la règle des populations identiques — rien n'est perdu, rien
        # n'est comparé à tort (relecture à neuf du 2026-12-25). Une note d'avant l'espace déclaré
        # (aucune clé) est du même juge : le banc n'a pas changé de version depuis.
        kept_space = (kept or {}).get(ITEM_SPACE_KEY)
        if kept_space and kept_space != space and set((kept or {}).get(PER_ITEM_KEY) or {}) - set(per_item):
            space = ''
            line.pop(ITEM_SPACE_KEY, None)
        if space:
            line[ITEM_SPACE_KEY] = space
        write_bench_note(
            note_rows,
            {'model_key': entry.model_key, 'value': line.pop('rate'), 'direction': 'lower',
                      'protocol': TRANSLATION_PROTOCOL, 'reference_sha256': digest.hexdigest(),
                      'reference_name': ref.get('name') or os.path.basename(os.path.dirname(sample)),
                      'detail': line}, groups=measured_groups, completes=bool(kept))
        # La note d'abord, puis seulement ce qu'elle rend inutile : un arrêt entre les deux ne perd rien.
        if waiting:
            pending.count(waiting)
        pending.drop(per_item)
        record_run(entry.model_key, size=chars, unit=TRANSLATION_UNIT, process_seconds=elapsed)
        from wama.common.reports import rebuild_reports_reading
        rebuild_reports_reading(TRANSLATION_METRIC)
    return {'outputs': len(entries), 'mean_confidence': None, 'load_s': None,
            'inference_s': round(elapsed, 2), 'saturated': False, 'scores': scores,
            'failures': failures, 'per_item': per_item, 'chrf_gap': rate, 'served_by': served_by,
            'retried': len(retried), 'recovered': recovered,
            'failed_attempts': sum(taken_up['attempts'].values()),
            'provider_attempts': sum(taken_up['provider'].values()),
            'unranged': dict(sorted(unranged.items())), 'held': len(held), 'stopped': len(stopped),
            'resumed': len(resumed),
            'unfinished': len(lasting), 'waiting': len(waiting), 'rounds': taken_up['rounds'],
            's_per_sentence': round(elapsed / len(ranged), 2) if ranged else None,
            'clock': (chars, TRANSLATION_UNIT, elapsed)}


#: La clé du détail d'une note finie en PLUSIEURS passages (`pending_passes`) : la date de sa première
#: réponse — d'une note d'OCR, ou par paire d'une note de traduction. Absente d'une note faite d'un trait.
ANSWERED_FROM_KEY = 'answered_from'


def _pair_before(kept: dict, group: str):
    """La mesure que la note `kept` porte de la paire `group`, telle que l'historique la garde
    (`internal_quality.write_bench_note`) : son chrF du corpus, `value` (l'écart moyen par phrase, l'échelle
    de la note), ses échecs, le jeu et le juge de ses phrases, la date de sa première
    réponse quand elle s'est finie en plusieurs jours. None pour une paire jamais mesurée."""
    from wama.model_manager.services.internal_quality import ITEM_SPACE_KEY, PER_ITEM_KEY
    score = (kept.get('scores') or {}).get(group)
    if score is None:
        return None
    items = [v for path, v in (kept.get(PER_ITEM_KEY) or {}).items() if path.split('/', 1)[0] == group]
    length = sum(n for _e, n in items)
    failed = (kept.get('failures_by_pair') or {}).get(group)
    since = (kept.get(ANSWERED_FROM_KEY) or {}).get(group)
    return {**score, 'value': round(sum(e for e, _n in items) / length, 4) if length else None,
            **({'failures': failed} if failed else {}), **({ANSWERED_FROM_KEY: since} if since else {}),
            **({ITEM_SPACE_KEY: kept[ITEM_SPACE_KEY]} if kept.get(ITEM_SPACE_KEY) else {})}


def _attempts_of_the_day(taken_up: dict, resumed: dict, failures: dict) -> dict:
    """`{élément: tentatives en échec}` à compter : celles du passage (`retry_rounds`), plus celle d'une
    réponse REPRISE en échec que le passage d'avant, arrêté net, n'a pas eu le temps de compter."""
    left = {path: 1 for path, kept in resumed.items() if failures.get(path) and not kept.get('counted')}
    return {**left, **taken_up['attempts']}


def translation_judge(ref: dict, chrf) -> str:
    """Le JUGE des phrases d'une référence de traduction : son format, la librairie qui note et la
    signature de sa métrique (version comprise) — ce qui, avec les phrases, fait la population."""
    return f'{ref["format"]}:{TRANSLATION_SCORER}:{chrf.get_signature()}'


def translation_item_space(reference_name: str, judge: str) -> str:
    """L'espace d'items que la note de traduction DÉCLARE (`internal_quality.ITEM_SPACE_KEY`) : le
    jeu d'où vient la référence (`measures.dataset_of_reference`) et le juge de ses phrases — deux notes
    du même espace se comparent au tirage sur leurs phrases communes (décision de Fabien du
    2026-12-24). '' quand la référence ne vient d'aucun jeu déclaré."""
    from wama.common.catalog.measures import dataset_of_reference
    dataset = dataset_of_reference(reference_name)
    return f'{dataset}|{judge}' if dataset else ''


def _translation_line_kept(entry: AIModel, ref: dict):
    """Le `detail` de la note de traduction rangée du modèle que la mesure COMPLÈTE : celle de la même
    référence, ou celle d'un autre jeu dont toutes les phrases sont des phrases de `ref` (même
    racine, même format, mêmes identifiants — le jeu fr↔en de FLORES+ dans le pivot anglais qui
    l'accueille, 2026-12-24) : elle est reprise, rien ne se perd. `{}` sans note, ou une note de la
    même référence sous un autre protocole (ses phrases ne se jugent pas de la même façon : rien
    n'est repris) ; None quand la note vient d'un autre jeu que `ref` ne contient pas, ou d'un autre
    protocole — `keep_other_set` refuse alors, comme avant."""
    from wama.common.models import ResultEvaluation
    from wama.model_manager.services.internal_quality import PER_ITEM_KEY
    row = (ResultEvaluation.objects.filter(app=RECALL_APP, object_type=TRANSLATION_OBJECT,
                                           object_id=entry.pk, metric=TRANSLATION_METRIC)
           .only('reference_name', 'detail', 'protocol').first())
    if row is None:
        return {}
    detail = row.detail or {}
    if row.protocol != TRANSLATION_PROTOCOL:
        return None if row.reference_name != ref.get('name') else {}
    if row.reference_name == ref.get('name'):
        return detail
    paths = {e['path'] for e in ref['entries']}
    items = detail.get(PER_ITEM_KEY) or {}
    if items and set(items) <= paths:
        return detail
    return None


def _merged_translation_line(kept: dict, per_item: dict, scores: dict, failures: dict,
                             elapsed: float, ref: dict, attempts: dict = None, provider: dict = None,
                             unavailable=(), unranged_items=(), counted=()) -> dict:
    """La note COMPLÉTÉE : ce que `kept` portait, ses paires remesurées remplacées par la mesure du
    jour (`per_item`, `scores`, `failures`). Rend le `detail` à ranger, plus `rate` (l'écart chrF
    sur toutes les phrases mesurées). `pairs_declared` : les paires de la référence — la note est
    COMPLÈTE quand `scores` les couvre toutes (le rapport le dit).
    `attempts` : `{phrase: tentatives en échec}` de la mesure du jour (`network_retry.retry_rounds`),
    rattrapées ou non — CUMULÉ par paire (`FAILED_ATTEMPTS_KEY`, `fold_failed_attempts`) : la
    connaissance des échecs du modèle, que la note ne perd plus quand une reprise les rattrape ni
    quand la paire se remesure (Fabien, 2026-12-25). `provider`, `unavailable` : la part de la
    SOURCE dans ces échecs (`retry_rounds`, 2026-12-26) ; `unranged_items` : les phrases des paires que
    la panne a laissées sans résultat — non rangées, la mesure d'avant de leur paire reste, mais elles
    ont été APPELÉES : elles comptent aux échecs gardés de leur paire (la disponibilité de la source).
    `counted` : les phrases reprises d'un passage interrompu (`pending_passes`) et comptées ce jour-là.
    Seuls les échecs des paires RANGÉES entrent dans `failures_by_pair`."""
    from wama.model_manager.services.internal_quality import FAMILIES_KEY, PER_ITEM_KEY
    fresh = set(scores)
    old_items = kept.get(PER_ITEM_KEY) or {}
    merged = {path: v for path, v in old_items.items() if path.split('/', 1)[0] not in fresh}
    merged.update(per_item)
    merged_scores = {g: s for g, s in (kept.get('scores') or {}).items() if g not in fresh}
    merged_scores.update(scores)
    # Une note d'avant le détail par paire ne dit que son TOTAL d'échecs : il est gardé sous la clé de
    # SES paires (« fr-en+en-fr »), tant qu'aucune d'elles n'est remesurée — on ne sait pas à
    # laquelle il revient.
    by_pair = dict(kept.get('failures_by_pair') or {})
    if 'failures_by_pair' not in kept and kept.get('failures'):
        by_pair['+'.join(sorted(kept.get('scores') or {}))] = int(kept['failures'])
    by_pair = {g: n for g, n in by_pair.items() if not fresh & set(g.split('+'))}
    for path in failures:
        group = path.split('/', 1)[0]
        if group in fresh:
            by_pair[group] = by_pair.get(group, 0) + 1
    # Les échecs se CUMULENT d'une mesure à l'autre, paire remesurée comprise (`fold_failed_attempts`).
    from wama.model_manager.services.internal_quality import fold_failed_attempts
    measured = {}
    for path in list(per_item) + list(unranged_items):
        if path in counted:
            continue
        measured[path.split('/', 1)[0]] = measured.get(path.split('/', 1)[0], 0) + 1
    tried = fold_failed_attempts(kept.get(FAILED_ATTEMPTS_KEY), attempts, failures, measured,
                                 kept_items=old_items, provider=provider, unavailable=unavailable)
    # Le temps : celui que la note portait (sa moyenne par phrase × ses phrases gardées) + le jour.
    kept_seconds = (kept.get('ms_per_sentence') or 0) / 1000.0 * len(merged.keys() - per_item.keys())
    seconds = kept_seconds + elapsed
    gap = sum(e for e, _n in merged.values())
    length = sum(n for _e, n in merged.values())
    return {'rate': round(gap / length, 4) if length else None,
            'errors': round(gap, 3), 'reference_length': length, 'unit': 'chrf_point',
            'sentences': len(merged), 'scores': dict(sorted(merged_scores.items())),
            'failures': sum(by_pair.values()), 'failures_by_pair': dict(sorted(by_pair.items())),
            FAILED_ATTEMPTS_KEY: dict(sorted(tried.items())),
            'pairs_declared': ref['pairs_declared'],
            PER_ITEM_KEY: merged, FAMILIES_KEY: {TRANSLATION_FAMILY: sorted(merged)},
            'ms_per_sentence': round(1000 * seconds / len(merged), 1) if merged else None}


#: Les tâches dont un détecteur peut entrer à un banc de rappel : à classes, et à VOCABULAIRE OUVERT
#: (2026-11-24 — SAM3, LocateAnything : la classe de la référence leur est donnée en description).
DETECTION_BENCH_TASKS = (ModelTask.DETECT.value, ModelTask.SEGMENT.value,
                         ModelTask.ZERO_SHOT_OBJECT_DETECTION.value)


def _class_candidates(cls: str) -> list:
    """Détecteurs installés qui CHERCHENT `cls` : ceux qui la déclarent (alias compris), et ceux
    qui lisent une description (`model_coverage.reads_prompt`) — le routeur de concepts confie à
    ces derniers ce qu'aucun détecteur dédié ne couvre, il faut donc pouvoir les comparer
    (`ROADMAP §17quater` A.3, 2026-11-24)."""
    from wama.common.services.model_coverage import classes_couvertes, reads_prompt
    return [m for t in DETECTION_BENCH_TASKS for m in models_for_task(t)
            if classes_couvertes(m, [cls]) or reads_prompt(m)]


def _bench_descriptor(entry: AIModel, cls: str) -> dict:
    """Le descripteur d'UN modèle pour l'ensemble commun (`DetectorSet`) : sa classe, et pour un
    modèle qui lit une description, cette classe EN description (`prompt`) — le chemin que prend
    le routeur, donc ce qui floutera."""
    from wama.common.services.model_coverage import reads_prompt
    descriptor = {'model_key': entry.model_key, 'path': entry.local_path, 'name': entry.name,
                  'classes': [cls]}
    if reads_prompt(entry):
        descriptor['prompt'] = cls
    return descriptor


def boxes_candidates(sample: str) -> list:
    """Detecteurs installes qui cherchent la classe d'une reference « vraies boites »."""
    import json
    with open(sample, encoding='utf-8') as f:
        return _class_candidates(json.load(f)['class'])


def recall_candidates(sample: str) -> list:
    """Les modeles a mesurer pour une reference : detecteurs installes qui cherchent sa classe."""
    return _class_candidates(read_recall_reference(sample)['class'])


from .code_bench import (CODE_FIX_OBJECT, CODE_FIX_PROTOCOL, CODE_FIX_TASK, bench_code_fix,  # noqa: E402
                         code_fix_candidates)

from .object_bench import OBJECT_SHAPE_OBJECT, bench_object_shape  # noqa: E402

# Un protocole par FAMILLE de tache. Ajouter une tache = ajouter une entree ici, jamais une
# commande de plus.
PROTOCOLS: dict[str, Callable] = {
    ModelTask.DETECT.value: _bench_detection,
    ModelTask.SEGMENT.value: _bench_detection,
    ModelTask.OBB.value: _bench_detection,
    ModelTask.POSE.value: _bench_detection,
    ModelTask.CLASSIFY.value: _bench_detection,
    ModelTask.CAPTIONING.value: _bench_description,
    ModelTask.DEPTH_ESTIMATION.value: _bench_depth,
    ModelTask.TEXT_GENERATION.value: _bench_generation,
    # Pas une tache de modele : un protocole de QUALITE sur les detecteurs (`detect`/`segment`)
    # qui couvrent la classe de la reference — cf. `_bench_recall`.
    'detect-recall': _bench_recall,
    # Rappel + precision sur un jeu ANNOTE (WIDER FACE val…) — cf. `_bench_boxes`.
    'detect-boxes': _bench_boxes,
    # Le temps propre seul, sur la référence d'un banc « vraies boîtes » — cf. `_bench_speed`.
    'detect-speed': _bench_speed,
    # Agrandissement et débruitage par construction (LPIPS contre l'original) — cf.
    # `_bench_upscale`.
    ModelTask.UPSCALE.value: _bench_upscale,
    ModelTask.DENOISE.value: _bench_upscale,
    # L'ORDRE en profondeur, arbitre = taille de visages annotés — cf. `_bench_depth_order`.
    'depth-order': _bench_depth_order,
    # Les MÈTRES, arbitre = une profondeur mesurée (laser, lidar) — cf. `_bench_depth_metric`.
    'depth-metric': _bench_depth_metric,
    # La LECTURE de documents, arbitre = les tests publiés d'un banc par page — cf. `_bench_ocr`.
    ModelTask.OCR.value: _bench_ocr,
    # La TRADUCTION, arbitre = la traduction publiée d'un jeu aligné — cf. `_bench_translation`.
    ModelTask.TRANSLATION.value: _bench_translation,
    # Le CODE des modèles de langue, arbitre = la garde d'un correctif de WAMA rejoué dans un arbre
    # jetable (M7, 2026-12-21) — cf. `code_bench`.
    CODE_FIX_TASK: bench_code_fix,
    # La FORME d'un objet fait d'une photo, arbitre = l'objet photographié — cf. `object_bench`.
    ModelTask.IMAGE_TO_3D.value: bench_object_shape,
}



def _with_tunings(table: dict, value) -> dict:
    """`table`, et une entrée par réglage de moteur déclaré (`engine_tuning.tunings`) : lue à l'appel, les
    apps déclarent les leurs au démarrage, après l'import de ce module."""
    from .engine_tuning import tunings
    return {**table, **{key: value(tuning) for key, tuning in tunings().items()}}


def protocols() -> dict:
    """Les protocoles du banc, réglages de moteur compris."""
    from .engine_tuning import tuning_protocol
    return _with_tunings(PROTOCOLS, tuning_protocol)


def protocol_candidates() -> dict:
    """`CANDIDATES`, réglages de moteur compris."""
    from .engine_tuning import tunable_models
    return _with_tunings(CANDIDATES, lambda tuning: lambda sample: tunable_models(tuning, sample))


def stops_at_deadline(protocol: str) -> bool:
    """Ce protocole s'arrête-t-il à une échéance pour reprendre ensuite (`STOPS_AT_DEADLINE`) ?"""
    from .engine_tuning import tunings
    return protocol in STOPS_AT_DEADLINE or protocol in tunings()


#: Protocoles dont les candidats ne se lisent pas par `models_for_task(tache)`.
CANDIDATES = {'detect-recall': recall_candidates, 'detect-boxes': boxes_candidates,
              'detect-speed': boxes_candidates, 'depth-order': depth_order_candidates,
              'depth-metric': depth_order_candidates, ModelTask.OCR.value: ocr_candidates,
              ModelTask.TRANSLATION.value: translation_candidates,
              CODE_FIX_TASK: code_fix_candidates}

#: La tâche de modèle d'un protocole qui n'en est pas une — là où un modèle NOMMÉ se cherche
#: (`run_bench(models=…)`) : le banc du code mesure des modèles de langue.
MODEL_TASK_OF = {CODE_FIX_TASK: ModelTask.TEXT_GENERATION.value}

#: Les candidats qu'une MESURE PAR TÂCHE fait entrer (2026-12-24, Fabien : « commence par […] l'entrée
#: aux mesures ») : tout modèle qui EXERCE la tâche, principale ou secondaire — un modèle de
#: conversation qui traduit ou lit une page n'avait de note de la tâche que par un banc tiers
#: (`benchmark_sync.task_note`), et la règle des tâches secondaires du tirage (2026-12-18) lui en
#: demande une. Le banc lancé sans modèle nommé garde `CANDIDATES` (la tâche principale seule).
ENTRY_CANDIDATES = {
    ModelTask.OCR.value: lambda sample: runnable_for_task(ModelTask.OCR.value, secondary=True),
    ModelTask.TRANSLATION.value: lambda sample: runnable_for_task(ModelTask.TRANSLATION.value,
                                                                  secondary=True),
}


def protocol_task(protocol: str) -> str:
    """La tâche de modèle que mesure le protocole `protocol`, '' quand il n'en nomme pas une (une
    détection par classe, un ordre de profondeur : leurs ensembles gardent la tâche de leurs modèles)."""
    task = _with_tunings(MODEL_TASK_OF, lambda tuning: tuning.task).get(protocol, protocol)
    return task if task in ModelTask.values else ''

#: Protocoles qui savent RANGER leur mesure (`--record`) et échantillonner (`--limit`).
RECORDING = ('detect-recall', 'detect-boxes', 'detect-speed', ModelTask.UPSCALE.value,
             ModelTask.DENOISE.value, 'depth-order', 'depth-metric', ModelTask.OCR.value,
             ModelTask.TRANSLATION.value, CODE_FIX_TASK, ModelTask.IMAGE_TO_3D.value)
SAMPLING = ('detect-boxes', 'detect-speed', ModelTask.UPSCALE.value, ModelTask.DENOISE.value,
            'depth-order', 'depth-metric', ModelTask.OCR.value, ModelTask.TRANSLATION.value,
            CODE_FIX_TASK, ModelTask.IMAGE_TO_3D.value)
#: Protocoles jugés contre une VÉRITÉ (vraies boîtes, image d'origine, profondeur mesurée) — leur
#: tableau dit une qualité ; les autres comparent des coûts ou des sorties (la vitesse range sa
#: mesure, mais sans vérité : `RECORDING` ne le dit pas).
GROUND_TRUTH = ('detect-recall', 'detect-boxes', ModelTask.UPSCALE.value, ModelTask.DENOISE.value,
                'depth-order', 'depth-metric', ModelTask.OCR.value, ModelTask.TRANSLATION.value,
                CODE_FIX_TASK, ModelTask.IMAGE_TO_3D.value)


def records(protocol: str) -> bool:
    """Ce protocole sait-il ranger sa mesure (`RECORDING`, ou un réglage de moteur) ?"""
    from .engine_tuning import tunings
    return protocol in RECORDING or protocol in tunings()


#: Protocoles qui savent BALAYER les seuils (`--sweep`, `SWEEP_THRESHOLDS`).
SWEEPING = ('detect-recall', 'detect-boxes')
#: Protocoles qui peuvent mesurer un modèle DISTANT : la clé et le profil de confidentialité d'un
#: compte le servent (`--user`).
ACCOUNT_BOUND = (ModelTask.OCR.value, ModelTask.TRANSLATION.value, CODE_FIX_TASK)
#: Protocoles rangés que seule la NUIT rejoue (décision C8 de Fabien, 2026-12-21 : « file de nuit ») —
#: avec la raison que la mesure par tâche affiche quand un autre geste les laisse (entrée à
#: l'installation, bouton « Mesurer… » : `model_evaluation.enroll` sans échéance). Le banc du code : un
#: passage vaut N tâches de plusieurs minutes chacune (arbre, deux lancements de Django, le rôle). Le
#: rattrapage de la campagne (`model_evaluation.catch_up`) les fait entrer avec son ÉCHÉANCE : le passage
#: s'arrête avant elle (`deadline`, reçu par la fonction du banc) et la nuit suivante le reprend.
NIGHT_REPLAY = {CODE_FIX_TASK: "banc du code : joué la nuit, dans la plage des tests, par le "
                               "rattrapage des mesures (un passage s'étale sur plusieurs nuits)"}

#: Protocoles qui savent s'ARRÊTER à une échéance et reprendre où ils en étaient (2026-12-28) : ceux qui
#: gardent chaque réponse au fur et à mesure (`pending_passes`, les tentatives du banc du code). Savoir
#: s'arrêter ne veut pas dire « la nuit seulement » (`NIGHT_REPLAY`) : une lecture de pages entre aussi à
#: l'installation et par le bouton, sans échéance. Les autres sont courts, ou recommencent à zéro.
STOPS_AT_DEADLINE = (ModelTask.OCR.value, ModelTask.TRANSLATION.value, CODE_FIX_TASK)

#: Ce que le banc a RANGÉ (`ResultEvaluation.object_type`) → le protocole qui le REJOUE (2026-12-19,
#: `WAMA_QUALITE §10.13` M2) : les mesures par tâche (`common/catalog/measures.py`) y font ENTRER un
#: modèle installé, sur la même référence, le même échantillon et le même seuil. L'étalonnage
#: (`DetectionCalibration:*`, `score_calibration`) n'y est pas : il n'entre pas dans le choix.
REPLAY = {RECALL_OBJECT: 'detect-recall', BOXES_OBJECT: 'detect-boxes',
          UPSCALE_OBJECT: ModelTask.UPSCALE.value, DENOISE_OBJECT: ModelTask.DENOISE.value,
          DEPTH_ORDER_OBJECT: 'depth-order', DEPTH_METRIC_OBJECT: 'depth-metric',
          OCR_TESTS_OBJECT: ModelTask.OCR.value, TRANSLATION_OBJECT: ModelTask.TRANSLATION.value,
          CODE_FIX_OBJECT: CODE_FIX_TASK, OBJECT_SHAPE_OBJECT: ModelTask.IMAGE_TO_3D.value}


def recorded_protocol(entry, object_type: str):
    """Le protocole sous lequel le banc RANGERA la mesure de `entry` pour ce rangement, None quand il
    ne dépend pas du modèle. L'agrandissement le nomme du FACTEUR du modèle (`UPSCALE_PROTOCOL`) :
    un modèle ×4 n'entre pas dans l'ensemble ×2 (`_bench_upscale`, même lecture de `scale`)."""
    if object_type == UPSCALE_OBJECT:
        scale = int((entry.capabilities or {}).get('scale') or 0)
        return UPSCALE_PROTOCOL.format(scale=scale) if scale >= 2 else ''
    return None


def _items_read(detail: dict):
    """Le nombre d'éléments qu'une mesure rangée a lus (images, pages, phrases), None s'il ne se lit pas."""
    count = (detail.get('images') or detail.get('pages') or detail.get('sentences')
             or detail.get('tasks'))
    if count is None and detail.get('unit') == 'image':
        count = detail.get('reference_length')
    return int(count) if count else None


def replay_options(protocol: str, reference: str, details: list) -> tuple:
    """`(échantillon, seuil, refus)` pour rejouer `protocol` sur `reference` COMME les mesures déjà
    rangées (`details`, leurs détails) : le nombre d'éléments qu'elles ont lus — l'échantillon
    régulier (`_sampled`) le reproduit à l'identique — et leur seuil, chacun le plus fréquent.
    Refus (texte) : une référence qui n'est pas un banc nommé lisible (`benchmark_reference`)."""
    from collections import Counter
    try:
        path = benchmark_reference(reference)
    except Exception as e:
        return 0, None, f"racine des jeux de données illisible : {e}"
    if not os.path.isfile(path):
        return 0, None, f"« {reference} » n'est pas un banc nommé disponible ({path})"
    counts = Counter(c for c in (_items_read(d) for d in details) if c)
    thresholds = Counter(d['threshold'] for d in details if d.get('threshold') is not None)
    limit = counts.most_common(1)[0][0] if counts and protocol in SAMPLING else 0
    if protocol == ModelTask.TRANSLATION.value:
        # Une note de traduction porte des paires ENTIÈRES, complétées une à une (2026-12-24) : le
        # rejeu prend les paires communes (`replay`), jamais un échantillon du total.
        limit = 0
    threshold = thresholds.most_common(1)[0][0] if thresholds else None
    return limit, threshold, ''


def replay(protocol: str, benchmark: str, model_key: str, *, limit: int = 0,
           threshold: Optional[float] = None, deadline=None, remeasure: bool = False) -> list:
    """Rejoue UN protocole rangé pour UN modèle, avec les options de la commande `bench` (le même
    seuil, le même échantillon) et `--record` — l'entrée d'un modèle dans un banc déjà passé.
    `deadline` : l'échéance de la nuit, passée aux bancs qui savent s'arrêter avant elle
    (`STOPS_AT_DEADLINE`). `remeasure` : le choix explicite de mesurer un modèle déjà mesuré chez un
    autre fournisseur (`run_bench`)."""
    options = {'remeasure': True} if remeasure else {}
    if deadline is not None and stops_at_deadline(protocol):
        options['deadline'] = deadline
    # Sans seuil rangé, celui de la fonction du banc (son défaut, le même que la commande `bench`).
    if threshold is not None and protocol not in (ModelTask.TEXT_GENERATION.value,
                                                  ModelTask.CAPTIONING.value):
        options['conf'] = threshold
    if records(protocol):
        options['record'] = True
    if protocol in SAMPLING:
        options['limit'] = limit
    if protocol in SWEEPING:
        options['sweep'] = False
    if protocol == ModelTask.TRANSLATION.value:
        options['pairs'] = translation_pairs_in_common(benchmark)
    return run_bench(protocol, benchmark_reference(benchmark), models=[model_key], **options)


def translation_pairs_in_common(benchmark: str) -> list:
    """Les paires de langues que TOUTES les notes rangées sur `benchmark` couvrent — celles qu'un
    modèle qui entre dans l'ensemble mesure (une note se complète paire par paire, 2026-12-24). Vide
    sans note : la référence entière. Deux notes qui ne couvrent pas les mêmes paires se comparent
    sur leurs phrases COMMUNES (décision de Fabien du 2026-12-24, `internal_quality.ITEM_SPACE_KEY`),
    et par paire depuis le 2026-12-25 (`group_family`) : ces paires-là ne bornent plus la
    comparaison, elles disent ce qu'un modèle entrant mesure d'abord."""
    from wama.common.models import ResultEvaluation
    covered = [set((d or {}).get('scores') or {}) for d in ResultEvaluation.objects.filter(
        app=RECALL_APP, object_type=TRANSLATION_OBJECT, metric=TRANSLATION_METRIC,
        reference_name=benchmark).values_list('detail', flat=True)]
    covered = [c for c in covered if c]
    return sorted(set.intersection(*covered)) if covered else []


def available_tasks() -> list:
    """Taches pour lesquelles un protocole existe — les autres restent a ecrire."""
    return sorted(protocols())


#: Les bancs qui mesurent un modèle DISTANT (`ACCOUNT_BOUND`) : où et sous quel protocole ils rangent sa note.
REMOTE_NOTES = {ModelTask.OCR.value: (OCR_TESTS_OBJECT, OCR_TESTS_PROTOCOL),
                ModelTask.TRANSLATION.value: (TRANSLATION_OBJECT, TRANSLATION_PROTOCOL),
                CODE_FIX_TASK: (CODE_FIX_OBJECT, CODE_FIX_PROTOCOL)}


def _measured_twin(entry, task: str) -> str:
    """Le modèle dont la note, sous le protocole ACTUEL de ce banc, sert aussi à `entry` — le même, chez un
    autre fournisseur (`model_evaluation.measured_elsewhere`) —, '' sans lui. Tous jeux compris : c'est par
    échelle que la note se partage. Une note d'un ancien protocole se lit toujours, sur SON échelle ; elle ne
    refuse rien ici, la mesure d'aujourd'hui en serait une autre."""
    from wama.common.models import ResultEvaluation

    from .model_evaluation import measured_elsewhere
    if task not in REMOTE_NOTES:
        return ''
    kind, protocol = REMOTE_NOTES[task]
    return measured_elsewhere(entry.model_key, ResultEvaluation.objects.filter(
        app=RECALL_APP, object_type=kind, protocol=protocol).exclude(model_key='')
        .values_list('model_key', flat=True))


#: Les bancs dont un court passage suffit à apprendre une VITESSE (leur retour porte `clock` : taille, unité,
#: secondes), et le nombre d'éléments de ce passage.
CLOCKED = (ModelTask.TRANSLATION.value,)
CLOCK_ITEMS = 40


def _clock(entry, task: str, protocol, sample: str, options: dict) -> bool:
    """Apprend la vitesse d'un modèle que ce banc refuse de noter parce qu'il l'est chez un autre fournisseur.
    La note se partage entre jumeaux, la vitesse non : elle est celle du lieu de calcul (`compute_place`). Sans
    elle, tout le lot se classe à la qualité seule (`eta_estimator.comparable_speeds`) — mesuré le 2026-12-29 : un
    jumeau jamais chronométré faisait tirer un traducteur près de quatre fois plus lent que son égal. Rien n'est noté."""
    from .eta_estimator import learned_speed, record_run
    if task not in CLOCKED or learned_speed(entry.model_key) is not None:
        return False
    played = protocol(entry, sample, **{**options, 'record': False, 'limit': CLOCK_ITEMS, 'alone': True})
    size, unit, seconds = played.get('clock') or (0, '', 0)
    if not (size and seconds):
        return False
    record_run(entry.model_key, size=size, unit=unit, process_seconds=seconds)
    return True


def run_bench(task: str, sample: str, *, models: Optional[list] = None, remeasure: bool = False,
              **options) -> list:
    """
    Passe chaque modele de `tache` sur `echantillon` et rend des mesures comparables.

    Un modele qui echoue n'interrompt pas le banc : il rend son erreur, parce qu'un modele
    illisible (poids TorchScript, format inattendu) est un RESULTAT — c'est ainsi qu'on a
    repere `yolopv2.pt`.

    Une mesure RANGÉE (`record`) d'un modèle que ce banc a déjà mesuré chez un autre fournisseur est
    refusée, et la ligne le dit (`measured_on`) ; sa vitesse, elle, s'apprend si on ne la sait pas (`_clock`) — sauf `remeasure`, le choix explicite (Fabien, 2026-12-27).
    """
    from .engine_tuning import tunings
    protocol = protocols().get(task)
    if protocol is None:
        raise ValueError(
            f"Aucun protocole pour la tache '{task}'. Disponibles : {', '.join(available_tasks())}")

    drawn = protocol_candidates()
    candidates = drawn[task](sample) if task in drawn else models_for_task(task)
    measures = []
    if models:
        wanted = {m.strip() for m in models}
        # Un modèle NOMMÉ qui exerce la tâche en SECONDAIRE est mesuré aussi (2026-12-18, décision de
        # Fabien : « on pourra évaluer en interne dans WAMA pour le tirage auto ») — installé, ou
        # servi par un fournisseur. Sans `--models`, le banc reste celui des spécialistes : il ne
        # lance pas en silence chaque modèle de conversation qui voit.
        known = {m.model_key for m in candidates}
        # Un réglage de moteur dit lui-même qui se mesure : un modèle nommé n'y entre pas d'office.
        candidates = candidates + [m for m in ([] if task in tunings() else runnable_for_task(
                                       MODEL_TASK_OF.get(task, task), secondary=True))
                                   if m.model_key not in known]
        candidates = [m for m in candidates if m.name in wanted or m.model_key in wanted]
        # Un modèle NOMMÉ que la tâche n'a pas pour candidat se dit (2026-12-06 : deux modèles de
        # langue à vision demandés au banc de lecture ont été passés sans un mot).
        found = {m.name for m in candidates} | {m.model_key for m in candidates}
        for name in sorted(wanted - found):
            measures.append({'model': name, 'name': name, 'vram_gb': None, 'outputs': None,
                             'mean_confidence': None, 'load_s': None, 'inference_s': None,
                             'saturated': False,
                             'error': f"pas un candidat de la tâche '{task}' (catalogue : tâche, "
                                      f"installation ou accès)"})

    # Un banc appelle les distants avec la clé de qui le lance : il laisse de la place à ses échanges.
    from wama.common.services.source_quota import in_background
    for m in candidates:
        try:
            holder = _measured_twin(m, task) if options.get('record') and not remeasure else ''
            if holder:
                from .model_evaluation import MEASURED_ELSEWHERE_TEXT
                measure = {'outputs': None, 'mean_confidence': None, 'load_s': None, 'inference_s': None,
                           'saturated': False, 'measured_on': holder,
                           'error': MEASURED_ELSEWHERE_TEXT.format(holder=holder)}
                try:
                    with in_background():
                        if _clock(m, task, protocol, sample, options):
                            measure['error'] += ' Sa vitesse, propre à ce fournisseur, est apprise.'
                except Exception:            # le refus reste la réponse ; la vitesse s'apprendra une autre fois
                    logger.warning('[bench:%s] vitesse de %s non apprise', task, m.model_key, exc_info=True)
            else:
                with in_background():
                    measure = protocol(m, sample, **options)
                measure['error'] = None
        except Exception as e:
            measure = {'outputs': None, 'mean_confidence': None, 'load_s': None,
                      'inference_s': None, 'saturated': False, 'error': f"{type(e).__name__}: {e}"}
        measure['model'] = m.model_key
        measure['name'] = m.name
        measure['vram_gb'] = m.vram_gb
        measures.append(measure)
        logger.info("[bench:%s] %s -> %s", task, m.model_key, measure)
    return measures
