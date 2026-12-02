# Face Analyzer — analyse faciale en vidéo expérimentale (WAMA Lab)

Application du monde **Lab** : extraction de variables comportementales et physiologiques depuis
des vidéos de visage (expérimentations en psychologie/ergonomie), croisables avec les autres
données du laboratoire.

**Accès** : `http://<serveur>/lab/face-analyzer/` (menu Applications → WAMA Lab). C'est une app
**Django** (`views.py`, `tasks.py`, `pipeline.py::FaceAnalysisPipeline`) — le `app.py` à la racine
n'est qu'un stub d'arguments, ne pas s'en servir.

## État vérifié le 2026-09-05

| Point | État | Mesure |
|---|---|---|
| Venv | **venv principal** (`venv_linux`) | import réel de `pipeline`, `emotions`, `tasks` + tâche Celery `process_video_task` |
| Backend **FER** (défaut de `EmotionRecognizer` seul — le défaut EFFECTIF de l'app est **DeepFace**, `pipeline.py:48`, `views.py:760` ; précisé le 2026-10-31) | ✅ réparé ce jour | il était **CASSÉ** : `fer` 25.10.3 a retiré `FER` de sa racine (classe déplacée dans `fer.fer`) et `requirements/linux.txt` demandait `fer>=22.5.0`, sans borne haute — la montée s'est faite seule |
| Backend **DeepFace** | ✅ fonctionnel | détection réelle sur image de synthèse, hors ligne. Remesuré le 2026-11-08 sur un portrait de la médiathèque système, par le chemin de l'app (`EmotionRecognizer` → `DeepFace.analyze`) : émotion, âge et genre rendus. **Sur quel appareil : cela dépend de l'ordre des imports du processus** — TensorFlow 2.21 ne voit la carte que si PyTorch a été importé avant lui (la copie système de `libnvJitLink` masque celle de la roue ; détail et mesures : `WAMA_MANIFEST_SPEC §7.1`, 2026-11-08). Sur la carte, sans `TF_FORCE_GPU_ALLOW_GROWTH`, il la prend entière ; avec, expression + âge + genre occupent ~4,6 Go qu'il ne rend jamais avant la fin du processus. Les VRAM déclarées (0,3 / 1,0 Go par poids, 2,5 Go par `DeepFaceBackend`) ne correspondent à aucun des deux cas |
| Poids DeepFace | ✅ rangés dans `AI-models` | **1,1 Go** déplacés de `$HOME/.deepface` vers `AI-models/models/vision/deepface` via `DEEPFACE_HOME` (posé dans `settings.py`) → **DÉCLARÉS** (origine GitHub, empreinte) et installables / désinstallables par la route depuis le 2026-10-12 (`utils/model_config.py:62-107`, `tests_deepface_weights.py`) |
| Poids FER / MediaPipe | embarqués dans les paquets pip | 2,3 Mo (`fer`), `.tflite` internes (`mediapipe`) — rien à ranger (ne vaut plus que pour FER, cf. ligne suivante) |
| Face landmarker MediaPipe (ajouté le 2026-10-31) | ✅ déclaré, installé par le model manager (2026-10-11) ; ✅ au contrat commun (2026-11-08) | `face_landmarker.task`, origine Google, `FACE_LANDMARKER_FILES` sous `MODEL_PATHS['vision']['mediapipe']`, entrée de `FACE_ANALYZER_MODELS` (`utils/model_config.py`) ; l'app ne le télécharge plus (`tests_mediapipe_weights.py`). Depuis le 2026-11-08, il est chargé par le backend du substrat (`common/backends/mediapipe_face_landmarker_backend.py`, contrat `face-landmark-detection`, tâche de sa ligne), que `FaceDetector` obtient par la porte commune : chargé une fois, gardé — il l'était à chaque image en temps réel. Mêmes repères, mesuré sur un portrait (écart 0,0) ; le repli sur l'API `solutions`, absente de MediaPipe 0.10.31, est retiré (`REMOVAL_LEDGER R230`) |
| Gardes | `tests.py` (7) → au 2026-10-31 : `tests.py` (8), `tests_deepface_weights.py` (3), `tests_mediapipe_weights.py` (7), `tests_surfaces.py` (5) | aucune ne charge de modèle ; elles tiennent les **jonctions** |

⚠ **Aucun test ne couvrait cette app** avant ce jour : elle a pourri en silence pendant des mois.
Le défaut FER n'était visible qu'en la lançant — d'où les gardes ajoutées.

## Ce que l'app analyse

| Module | Fichier | Sorties |
|---|---|---|
| Émotions | `wama/common/backends/emotions.py` (substrat depuis le 2026-09-07 ; « `emotions.py` » de l'app jusqu'au 2026-10-31) | 2 backends au choix : **FER** (rapide, émotions seules) ou **DeepFace** (plus précis + âge/genre — `enable_age_gender` DeepFace-only) |
| rPPG | `rppg.py` | fréquence cardiaque estimée par photopléthysmographie à distance |
| Respiration | `respiration.py` | fréquence respiratoire |
| Regard | `eye_tracking.py` | indicateurs oculométriques |

Détection de visage : **MediaPipe**. Le backend émotions se choisit dans l'interface
(« Backend émotions : FER (rapide) / DeepFace (complet) », « Âge & Genre » activable en DeepFace).
**Défaut : DeepFace** (`PipelineConfig.emotion_backend`, `pipeline.py:48`). Le choix est appliqué
en temps réel (`views.py:766-777`) **et en mode vidéo** depuis le 2026-10-31 : `video.html:613-614`
l'envoie, la config de session le garde (`views.py:121-123` ; un moteur inconnu, le backend le ramène à FER — `emotions.py:203-206`) et la tâche
le passe au pipeline (`tasks.py:113-114`). Jusque-là le mode vidéo jetait le choix et tournait
toujours sur DeepFace avec âge et genre. Garde : `tests.EmotionBackendReachesTheVideoTaskTest`
(contre-épreuve faite : la tâche ou la vue privée du choix → rouge).

## La surface d'analyse (2026-10-29) — les mesures en courbes synchronisées

`/common/surface/face_analyzer/analysis/<uuid>/` : la vidéo d'une session, horloge de l'axe
partagé, et ses mesures image par image en courbes qui suivent la lecture (un trait à l'instant
joué, un clic dans un graphe y amène la vidéo). Page en **lecture seule**, servie par les vues
communes des surfaces ; toutes ses briques sont universelles (`timeseries_chart`, `video_view`,
`media_transport` sans média) — les premières briques d'interface du monde Data
(`docs/construction/mondes/WAMA_DATA_WORLD.md §8.4`).

- `series.py` — les lignes `AnalysisFrame` deviennent UNE donnée typée
  `TypedFrame(timeseries)` ; chaque colonne se DÉCLARE (`COLUMNS` : nom, libellé, unité, chemin
  dans le `to_dict()` du module qui l'a écrite). Une colonne vide sur toute la session (module non
  activé) n'est pas rendue. Les émotions et leurs noms viennent du module commun
  (`EmotionRecognizer.EMOTION_LABELS` / `EMOTION_NAMES`).
- `surfaces.py` — la surface `face_analyzer.analysis` (graphes : cœur, variabilité, respiration,
  yeux, émotions, pose de la tête).
- Tests : `tests_surfaces.py`.

⏳ Suite (décision de Fabien, 29/10) : l'app passe à la **file commune** ; cette surface devient la
page d'édition ouverte depuis la card, le temps réel une page « Live ».

## Installation

⚠ **Cette section annonçait des « venvs isolés » (`venv_win/`, `venv_linux/`) — c'est PÉRIMÉ**
(corrigé le 2026-09-04 après vérification). L'app tourne dans le **venv principal**, comme toute
autre app WAMA : elle est en `INSTALLED_APPS`, sa tâche est routée vers la file `gpu`, et FER,
DeepFace, MediaPipe et TensorFlow s'importent réellement depuis `venv_linux` (mesuré, import réel
et non `find_spec`). Les deux dossiers de venv restés ici sont des **reliquats** de l'époque
autonome — `venv_linux/` n'a d'ailleurs jamais servi (créé sous Windows : arborescence
`Scripts/Lib`, 0 paquet installé).

Cette contradiction interne — le haut de ce même fichier disait déjà « c'est une app Django,
`app.py` n'est qu'un stub, ne pas s'en servir » — a réellement induit en erreur.
*Une doc qui se contredit coûte plus cher qu'une doc absente.*

```bash
# Depuis la racine du dépôt, dans le venv PRINCIPAL :
pip install -r wama_lab/face_analyzer/requirements/linux.txt
```

⚠ **Ne pas lancer cette commande telle quelle sur le venv principal.** Mesuré le 2026-09-04 par
simulation (`pip install --dry-run`, lecture seule) : elle rétrograderait **tensorflow 2.21.0 →
2.20.0** (pin `tf-keras` de ce fichier) et **nvidia-nccl-cu12 2.30.4 → 2.27.5**, qui est une
dépendance de **torch** (*depuis le 2026-12-02 le venv porte la 2.27.5, la version que torch
épingle : ce second recul n'a plus lieu — `requirements_linux.txt`*). Les pins de ce fichier demandent une passe d'harmonisation avant d'être
raccordés à la chaîne d'installation racine — c'est pourquoi `requirements_linux.txt` le NOMME
sans l'inclure.

*C'est aussi la démonstration du critère : la simulation a vu la casse avant qu'elle arrive, là
où `pip check` — 46 conflits sur un venv qui marche — n'aurait rien dit d'utile.*

Paquets clés : `opencv-python`, `numpy`, `scipy`, `mediapipe`, puis **au moins un** backend
émotions — `fer` (léger) et/ou `deepface` (complet ; les deux tirent TensorFlow, ~0,5-1 Go).

Migrations : `python manage.py makemigrations face_analyzer && python manage.py migrate face_analyzer`.

### Vérification

```bash
python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings'); django.setup()
from wama_lab.face_analyzer.pipeline import FaceAnalysisPipeline
print('Face Analyzer imports OK')
import mediapipe, cv2
print('MediaPipe', mediapipe.__version__, '/ OpenCV', cv2.__version__)
for mod, nom in (('fer', 'FER'), ('deepface', 'DeepFace')):
    try: __import__(mod); print(nom, 'backend: OK')
    except ImportError: print(nom, 'backend: NOT INSTALLED')
"
```

## Journalisation

Logger `wama_lab.face_analyzer` (console) — passer le niveau à `DEBUG` dans `LOGGING` des
settings pour le détail par frame.

## Dépannage

- **MediaPipe ne s'initialise pas** / **erreurs CUDA via TensorFlow (FER)** : une librairie se
  (ré)installe par la ROUTE — son manifeste `library`, puis `manage.py install_library <clé>
  --apply` (`AGENTS.md`, « librairies et modèles par la route ») —, jamais par un `pip install` à
  la main. *(Corrigé le 2026-11-08 : ces deux lignes prescrivaient `pip install mediapipe==0.10.9`
  — une version antérieure à celle du venv de référence, 0.10.31 — et `pip install tensorflow-cpu`.)*
  Le Face Landmarker absent, son chargement le dit : `pull_model face_analyzer:mediapipe-face-landmarker`.
- **Mémoire limitée** : décocher « Émotions » (le module le plus gourmand) avant de lancer.

---

*Ce README a absorbé l'ex-`INSTALLATION.md` le 2026-08-27 (archivé
`docs/construction/archive/FACE_ANALYZER_INSTALLATION.md`) — un domaine = un fichier.*
