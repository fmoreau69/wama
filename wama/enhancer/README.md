# Enhancer - AI Image/Video Upscaling

## 🎯 Vue d'ensemble

**Enhancer** est une application Django intégrée à WAMA qui permet d'améliorer la qualité des images et vidéos en utilisant l'intelligence artificielle.

Elle exploite la librairie **[QualityScaler](https://github.com/Djdefrag/QualityScaler)** pour fournir :
- Upscaling x2/x4 avec plusieurs modèles AI
- Débruitage intelligent
- Support GPU via CUDA (Linux) ou DirectML (Windows) — `onnx_providers`, `wama/common/utils/onnx_utils.py:35-50`
  (« DirectML (Windows) » seul jusqu'au 2026-10-31)
- Traitement par lots
- **Choix « Automatique » (2026-09-21)** : le modèle est tiré AU LANCEMENT par la brique commune
  d'auto-sélection (catalogue + VRAM libre), restreint au **facteur d'agrandissement** demandé
  (×2 / ×4) et pesé par le **curseur Rapide ↔ Qualité** ; côté audio, « Automatique » arbitre
  DeepFilterNet (rapide) ↔ Resemble (qualité) et décline le NFE du curseur. Un modèle désigné
  reste respecté tel quel. Déclarations de l'app : `utils/auto_model.py`.
- **Prévision et qualité MESURÉE (2026-10-14)** : le facteur est un BESOIN déclaré au schéma du
  select (`params.py`, `options_resolution.needs`) — le lancement le lit sur l'élément, la
  prévision « Prévu : … — réévalué au lancement » dans le formulaire ; elle s'affiche de nouveau
  et suit le facteur. ⚠ Jusqu'à ce jour, l'« auto » image rendait son REPLI (`RealESR_Gx4`) quel
  que soit le curseur : la liste « agrandir, débruiter » n'avait pas de catégorie au tirage
  (`ROUTE §F4b`, bloc du 14/10). Le curseur classe sur une mesure WAMA : le banc par construction
  `manage.py bench --task upscale --benchmark upscale_div2k_val_v1 --record` (DIV2K val, LPIPS —
  `WAMA_QUALITE §3`), relu au tri (étage 3) ; la vitesse mesurée y sert de coût. Un agrandisseur
  installé ensuite n'entre dans le classement qu'une fois passé au banc. Le débruiteur suit la même
  route (`--task denoise`, 2026-12-04).

## ✨ Fonctionnalités

### Images
- ✅ **7 modèles AI** déclarés par l'app (RealESR, BSRGAN, IRCNN) + les agrandisseurs installés
  depuis le model manager (Swin2SR, SPAN, GaterV3 — `SUPPORTED_MODELS`, 10 entrées,
  `wama/common/backends/ai_upscaler.py:30-95`, compté le 2026-10-31)
- ✅ **Upscaling** jusqu'à 4x la résolution originale
- ✅ **Débruitage** avec modèles spécialisés
- ✅ **Blending** pour mélanger avec l'original
- ✅ **Tiling automatique** pour grandes images
- ✅ **Multi-GPU** support

### Vidéos
- ✅ **Traitement image par image, par le rendu COMMUN** (`common/utils/video_render.render_video`,
  2026-10-29, décision de Fabien : « on porte l'upscale vidéo sur le rendu commun en conservant le
  son comme Anonymizer ») — le même que le floutage de l'Anonymizer :
  - **le son est gardé** : l'audio de la source est RECOPIÉ paquet par paquet, à ses propres temps
    (encodé au codec du conteneur seulement quand celui-ci ne l'accepte pas), jamais étiré ;
  - **chaque image agrandie à SON horodatage d'origine** (PyAV) : une cadence variable garde ses
    temps, rien ne s'étire ;
  - **le format d'origine, en un seul encodage**, aux codecs d'une conversion vers ce format
    (`converter.video_backend.rendering_encoding` : H.264 « visuellement sans perte » pour MP4/MOV/
    MKV) ; un conteneur hors de cette table sort en `.mp4`, et la card range ce fichier-là
    (`path` rendu par la route) ;
  - la taille de sortie est celle de l'image AGRANDIE ; « Garder la résolution d'origine » reste au
    process « Sortie » (ci-dessous).
  Jusque-là : extraction des images en PNG par ffmpeg, puis réencodage H.264 à la cadence NOMINALE
  — la vidéo sortait **muette** (constat de la revérification du 2026-10-29) et une cadence variable
  s'étirait. Gardes : `enhancer.tests.VideoRouteKeepsItsSoundTest` (vraie vidéo sonore, agrandisseur
  doublure), `enhancer.tests_task.VideoQueueTest` (le fichier rangé est celui écrit),
  `common.tests.tests_video_render` (taille changée, son, temps des images, interruption).

### Garder la résolution d'origine (images et vidéos, 2026-10-16)

Un réglage du volet et de la modale ⚙ (`output_keep_size`, chip « Résolution d'origine ») : la
qualité gagnée par l'amélioration, **sans le poids d'un fichier agrandi**. La sortie revient aux
dimensions de l'ENTRÉE (`width`/`height` de l'élément), par le **converter**, au process
**« Sortie »** de la card (`output_process.output_step(input_size=…)`, brique commune) — dans le
même passage que le format de sortie ; « Original » réencode dans le format du fichier. L'image
agrandie est gardée à côté (`native_outputs`) : cocher ou décocher ne relance que la Sortie, jamais
l'amélioration, et la card affiche les dimensions du fichier final. Une taille que le converter n'a
pas atteinte arrête la Sortie en le disant. Gardes : `tests_output_formats.KeepTheInputSizeTest`
(vrai converter, image et vidéo), `enhancer.tests.OutputKeepSizeTest`.

Format, qualité et résolution d'origine sont déclarés par la brique COMMUNE
(`output_formats.output_format_params(('image', 'video'), keep_size=True)`, 2026-10-28) : formats
groupés par nature, qualité affichée seulement quand le fichier est réencodé — un format choisi,
OU la résolution d'origine gardée (Fabien : « on peut vouloir garder la résolution d'origine et
changer le format et la qualité »). Le domaine audio a sa section Sortie au volet depuis le même
jour (ci-dessous).

### Audio (branche dédiée)

L'app porte aussi une **amélioration audio** complète (modèle `AudioEnhancement`,
`backends/audio_backend.py`, ~30 routes `audio/*` dans `urls.py` : 31 au 2026-10-31) : débruitage
DeepFilterNet et resemble-enhance, avec sa propre file. **Le modèle porte son moteur** (2026-12-02) :
la route reçoit la CLÉ du modèle résolu et passe par la porte de la tâche `audio-enhance`
(`common/backends/audio_enhancement_base.py::restore_audio` → `backend_instance_for_key` →
`run_contract`), que le prétraitement du transcriber et la chaîne du converter empruntent aussi.
Les deux moteurs (`common/backends/audio_enhancer.py`) sont des backends du contrat
`AudioEnhancementBackend` ; un modèle `audio-enhance` qui arrive par la route (un backend validé au
contrat) est lancé par SON moteur. Jusque-là l'aiguillage nommait deux moteurs en dur, et tout
autre modèle aurait été exécuté par Resemble. Les batchs (import multi-fichiers, actions de lot) sont
câblés sur les deux branches.

✅ **Le son rendu garde les canaux de sa source (2026-12-14, Fabien : « on améliore en gardant les
propriétés de la source »).** Jusque-là un son stéréo ressortait MONO : Resemble Enhance mélangeait
toujours les canaux (depuis sa création, `3dc12090d`, 2026-03-10, sans raison écrite), DeepFilterNet
au-delà de 10 min (son garde-fou mémoire du 2026-07-25, `b6b23b753`, écrit pour le transcriber, qui
veut du mono, lisait par `decode_window`, qui ne rend qu'un canal), et l'isolateur de voix toujours
(le contrat `read_input`). Les modèles de la tâche travaillent en mono : la porte leur donne
désormais UN canal à la fois et recompose le son (`audio_decode.split_channels` /
`merge_channels`), pour tout moteur, et l'Enhancer comme le Converter en héritent. Mesuré sur les
vrais moteurs (une voix par canal, bruit indépendant) : chaque canal rendu ressemble à SA voix (0,92
à 0,98) et pas à l'autre (0,01), DeepFilterNet court et sur 11 min, Resemble court. Le mono du
transcriber reste un geste de la porte (`mono=True`). Garde :
`tests_backend_contract_routing.…test_the_restored_sound_keeps_the_channels_of_its_source`
(contre-épreuve : la porte qui passe la source entière → rouge).
✅ **La FRÉQUENCE et la QUANTIFICATION de la source aussi** (2026-12-14, Fabien : « Oui fais 1 »).
Avant, le son sortait à la fréquence du modèle (48 kHz pour DeepFilterNet et l'isolateur, 44,1 pour
Resemble) et en 16 bits. ⚠ L'outil officiel de DeepFilterNet remet pourtant la fréquence d'entrée
(`df/enhance.py:88-89`, site-packages) : c'est notre intégration qui s'en écartait. Désormais :
- les moteurs écrivent en flottants (`audio_enhancer.py`, Resemble et les deux chemins de
  DeepFilterNet ; RF64 au-delà de 4 Go) ;
- la porte rend le son à la fréquence de la source et à sa quantification
  (`audio_decode.merge_channels(rate=, codec=)` + `pcm_codec_for`). Le rééchantillonnage passe par
  soxr à haute précision : il ne change ni la hauteur ni la durée. Une réduction de profondeur se
  fait avec un dither triangulaire. Un 24 bits reste 24 bits ; une source compressée (MP3, AAC) n'a
  pas de profondeur et passe en 16 bits.
- Une seule exception, que le moteur déclare : quand il ÉLARGIT la bande (`extends_bandwidth` —
  Resemble hors du mode « denoise ») ET que la source est rangée trop bas pour porter toute la bande
  audible (`FULL_BAND_RATE` = 40 kHz). Le son garde alors la fréquence du moteur, sinon les aigus
  reconstruits n'y tiendraient pas. Une source à 44,1 ou 48 kHz porte déjà tout ce que l'oreille
  entend (Fabien) : elle revient toujours à sa fréquence.

Garde : la même, avec quatre contre-épreuves rouges (fréquence non rendue, quantification forcée à
16 bits, borne de bande retirée, exception ignorée).

✅ **« Original » = le FORMAT de l'entrée, dans toutes les apps** (même jour, Fabien). Le process
« Sortie » rendait sous « Original » le fichier du moteur, donc un WAV pour un MP3 restauré. Il rend
désormais le format de l'ENTRÉE principale de la card (`output_formats.input_format`, lu par
`output_process.output_step`). Le fichier du moteur reste gardé à côté (`.native`), pour rejouer la
sortie seule. Une card sans entrée de même nature garde le format du moteur : le composer, le
synthesizer, une image devenue vidéo. Un format d'entrée que la sortie ne sait pas écrire (AIFF,
HEIC) aussi. Garde : `tests_output_formats.OriginalIsTheInputFormatTest`.

✅ **DeepFilterNet 3 s'installe par la route depuis le 2026-11-02** (`REMOVAL_LEDGER R203` ; constat
du 2026-10-31). Avant, sa ligne `enhancer:deepfilternet` ne déclarait aucun fichier et le moteur
laissait la librairie tirer, au premier usage, l'archive de la BRANCHE `main` du dépôt
(`init_df("DeepFilterNet3")`). La version officielle n'est publiée qu'en ARCHIVE dans l'arbre du
dépôt (`models/DeepFilterNet3.zip` — les versions GitHub v0.5.2 à v0.5.6 ne portent que des
binaires ; aucun miroir du Hub n'a ces octets, `fal/DeepFilterNet3` sert un `model.safetensors`
CONVERTI). Le manque était donc DANS la route, et s'y est comblé : le pilote `files` lit un fichier de
l'arbre d'un dépôt GitHub figé au COMMIT et un MEMBRE d'archive zip, l'archive et le membre épinglés
à leur empreinte (`model_installer._pull_archive_member`). Les deux fichiers sont DÉCLARÉS à côté du
moteur (`common/backends/audio_enhancer_files.py` — `deepfilternet_files.py` à sa naissance, renommé
le même jour pour porter aussi Resemble : archive au commit `82b0c7ad`, `config.ini`
2 067 o et `checkpoints/model_120.ckpt.best` 8 714 073 o, identiques octet pour octet à ceux qui
étaient en place) ; la découverte mesure leur présence, la route les installe et les désinstalle ;
le moteur lit son dossier par CHEMIN et, s'ils manquent, refuse en nommant la route. Les glus qui le
chargent le demandent d'abord à la route (`ctx.ensure_model`) : la file audio par le squelette, le
`denoise` du transcriber, et le post-traitement audio du convertisseur.

✅ **Resemble Enhance aussi, le même jour** (`REMOVAL_LEDGER R208`, demande de Fabien). Sans
dossier, `load_enhancer(run_dir=None)` appelait `download()` (module `resemble_enhance.enhancer.download`)
à chaque premier chargement d'un processus : `git clone` du dépôt du Hub DANS son propre paquet
(`site-packages/resemble_enhance/model_repo`, 1,9 Go avec les vidéos de démonstration et l'historique
LFS), puis `git pull` + `git lfs pull` sur la BRANCHE. Le moteur ne lit que deux fichiers
(`enhancer_stage2/hparams.yaml` et le point de contrôle `ds/G/default/mp_rank_00_model_states.pt`,
713 176 232 o — le débruiteur en est un sous-module) : ils sont DÉCLARÉS au commit `4e3510ce` du
dépôt du Hub `ResembleAI/resemble-enhance` (`RESEMBLE_FILES`, taille et empreinte publiées par le
Hub, identiques au clone), installés par le pilote `files` dans `MODEL_PATHS['speech']
['resemble_enhance']`, et passés à la librairie par leur dossier (`run_dir=`). Aucune brique neuve :
le pilote `files` lisait déjà un fichier du Hub à un commit (Bark, Phonon). La file audio le demande
par son squelette (le moteur résolu est le modèle de la card), le banc `asr_eval_corpus` par
`install_and_wait` ; le moteur refuse en nommant la route si les fichiers manquent.

**Même modèle de réglages que l'image/vidéo (2026-10-28, porté d'un bloc)** : l'élément audio
NAÎT avec le volet — dépôt de card ou de lot, « Envoyer vers » du gestionnaire de fichiers, outil
`add_to_enhancer` de l'assistant (le seul créateur des deux domaines depuis le 2026-11-25 : le
domaine se lit à la nature du fichier, ou se nomme — `add_to_audio_enhancer` retiré,
`REMOVAL_LEDGER R246`), tous par `views.new_audio_settings` (défauts du schéma ←
volet retenu de l'auteur ← ce qui est posté) ; ce qui est posté devient la mémoire du volet
(`save_panel_settings`), réaffichée à la page ; ▶ d'une card ou d'un lot lance avec les réglages
STOCKÉS de l'élément (avant : le volet était réappliqué en silence à chaque ▶) ; « Tout démarrer »
applique le volet entier, des deux domaines. Une seule fonction applique les réglages
(`_apply_audio_settings`, au lieu de quatre listes recopiées). Le réglage de force du débruitage
porte le nom de sa colonne (`denoising_strength`, ex-`strength` ; le catalogue de Resemble suit,
`model_registry`). La ⚙ de lot des deux domaines est remplie (contextes `panel`/`item`/`batch`) et
le lot audio a ses routes `audio/batch/<pk>/update|promote|realign` (fabrique commune
`make_batch_views`). L'outil de l'assistant lit moteurs et modes au catalogue et au schéma au lieu
de deux listes figées. Garde : `tests_panel_memory.AudioPanelMemoryTest`.
L'outil du domaine image/vidéo, `add_to_enhancer`, naît de même depuis le 2026-10-29
(`views.new_enhancement_settings`) : il créait l'élément sur des défauts écrits (`RealESR_Gx4`,
sans débruitage) quel que soit le volet, et ne refusait aucun modèle (un select de catalogue n'a
pas de `choices`). Garde : `PanelMemoryTest.test_the_assistant_tool_is_born_with_the_author_settings`.

✅ **La durée d'une card audio se lit à sa naissance (2026-12-16).** Le dépôt, la désignation et
« Envoyer vers » la lisaient par `video_utils.get_media_info`, un lecteur vidéo qui échoue sur un
son (l'erreur avalée), et le dépôt par chemin ne la lisait pas : les cards audio portaient 0,0 s,
chips et ETA compris. Tous passent par la sonde commune `media_probe.learn_duration` ; une card née
d'une URL, par l'ingest commun, que les deux modèles de l'app déclarent
(`WAMA_INGEST['duration_field']`). Les cards d'avant gardent leur 0,0. ⏳ La jumelle `enhancer_01`
ne lit aucune durée (ni l'analyse vidéo de `_analyze_media`) : chantier du générateur — détail et
reste dans `PROSPECTION_PIPELINE.md`, « Restes du chantier » de l'amélioration audio, 5 bis.
Gardes : `tests_panel_memory.AudioPanelMemoryTest`, `tests_source_ingest.IngestFilledFieldsTest`.

### Formats Supportés

Les extensions sont celles de la taxonomie commune (`app_registry.IMAGE_EXTENSIONS`,
`VIDEO_EXTENSIONS`, `AUDIO_EXTENSIONS`, déclarées à `APP_CATALOG['enhancer']['input_extensions']`)
— la liste qui vivait ici, et les trois que les portes d'arrivée recopiaient, étaient plus courtes
(`ROUTE §11 #42` ③, 2026-11-01). Le domaine qui reçoit un fichier est celui de sa nature
(`app_modes.arrival_domain`) : image ou vidéo → Image / Vidéo, son → Audio.

**Le GIF passe par la route VIDÉO** : la taxonomie le range en image, mais un GIF animé n'aurait
que sa première image agrandie par la route image. Le domaine Image / Vidéo le déclare
(`APP_MODES['enhancer']`, `extension_natures`), et toutes les portes le lisent.

## 📦 Installation

### Étape 1 : Dépendances Python

```bash
# Activer l'environnement virtuel
source venv/bin/activate  # Linux/Mac
# ou
venv\Scripts\activate  # Windows

# Installer les dépendances
pip install onnxruntime-directml  # Pour Windows avec GPU DirectML
# OU
pip install onnxruntime-gpu  # Pour Linux/Mac avec CUDA

# Autres dépendances (normalement déjà installées)
pip install opencv-python
pip install Pillow
```

### Étape 2 : Télécharger les Modèles AI

Les modèles ONNX ne sont **pas inclus** dans le repository (trop volumineux).

#### Par la route d'installation (depuis le 2026-10-11)

Les sept modèles sont DÉCLARÉS par l'app (`utils/model_config.ENHANCER_MODELS`, champ `files` :
chemin, taille, empreinte et ORIGINE de chaque fichier). Leur ligne existe au catalogue même
absente, et s'installe comme tout modèle : bouton « Installer » du model manager,
`python manage.py pull_model enhancer:<id>` (la même demande, `request_install` : garde d'espace disque,
tâche suivie, journal ; pilote `files`). `python manage.py install_requires enhancer` n'en installe un que si
aucun modèle en place ne sert déjà le besoin (agrandir, débruiter) : les autres viennent à la demande
(2026-12-04, `PROSPECTION_PIPELINE` « Un modèle en place d'abord »).

**Origine** : le miroir du Hub `svjack/AI-onnx`, figé à son commit. Les versions GitHub de
QualityScaler (source « principale » de l'ancien téléchargeur) ne publient plus aucun fichier
(mesuré le 2026-10-11) ; le miroir sert des fichiers aux empreintes IDENTIQUES à ceux qui tournaient
ici. Il ne déclare pas de licence — accepté (décision de Fabien, 11/10) parce que l'empreinte
épinglée garantit les octets. L'Anime y porte un autre nom (`RealSRx4_Anime_fp16.onnx`) : la
déclaration le dit.

⚠ **Supprimés le 2026-10-11** (`docs/construction/suivi/REMOVAL_LEDGER.md`) : le téléchargement au
démarrage de `runserver` (`apps.py`), `utils/model_downloader.py` et la commande
`download_enhancer_models` — un second chemin d'installation, sans garde d'espace disque, sans
empreinte, sans journal.

```
AI-models/models/upscaling/onnx/      (MODEL_PATHS['upscaling']['onnx'])
├── RealESR_Gx4_fp16.onnx          (2,4 Mo)
├── RealESR_Animex4_fp16.onnx      (1,3 Mo)
├── BSRGANx2_fp16.onnx             (33,7 Mo)
├── BSRGANx4_fp16.onnx             (33,8 Mo)
├── RealESRGANx4_fp16.onnx         (33,7 Mo)
├── IRCNN_Mx1_fp16.onnx            (0,4 Mo)
└── IRCNN_Lx1_fp16.onnx            (0,4 Mo)
```

#### Agrandisseurs installés depuis le model manager (2026-10-06)

Le select « Modèle AI » liste le CATALOGUE par tâche (`upscale`, `denoise`) et stocke des clés de
catalogue (`enhancer:BSRGANx4`, `huggingface:org/depot`) — route F4b étape ⑤
(`WAMA_APP_GENERATION_ROUTE.md §F4b`). Un agrandisseur ONNX installé par la chaîne de prospection
y entre sans code : son manifeste porte `task: upscale`, `scale` et le moteur `onnxruntime`, et
`AIUpscaler` le sert dès que son entrée `SUPPORTED_MODELS` le NOMME (`model_key` seul — facteur,
VRAM et fichier sont lus au registre). Premier cas : **Swin2SR realworld ×4**
(`onnx-community/swin2SR-realworld-sr-x4-64-bsrgan-psnr-ONNX`, Apache-2.0), le plus FIDÈLE au banc
du 2026-10-06 (rendu doux, peu d'invention). Détail, banc et restes (SPAN, GaterV3 : poids publiés
hors HuggingFace) : `wama/model_manager/PROSPECTION_PIPELINE.md §Session du 2026-10-06`.
→ SPAN et GaterV3 **servis depuis le 2026-10-07** (version GitHub, pilote `github` ;
`ai_upscaler.py:84-94` — noté le 2026-10-31).
⚠ **Jusqu'au 2026-10-14, Swin2SR plantait** sur toute image dont un côté n'est pas multiple de 8
(`Reshape /swin2sr/patch_unembed`, onnxruntime) : ses fenêtres découpent l'image en carreaux de
8 px. Le modèle le DÉCLARE dans son `preprocessor_config.json` (`do_pad`, `pad_size: 8`) ;
`AIUpscaler` le lit, complète l'entrée en symétrique (image entière comme tuiles) et recadre la
sortie. Mesuré ensuite au banc DIV2K : LPIPS 0,326 en ×4, derrière SPAN, RealESRGAN, BSRGAN et
RealESR_G — fidèle mais doux, ce que LPIPS pénalise (`WAMA_QUALITE §3`, ligne `upscale`).

### Étape 3 : Migrations Django

```bash
# Créer les migrations
python manage.py makemigrations enhancer

# Appliquer les migrations
python manage.py migrate enhancer
```

### Étape 4 : Collecter les fichiers statiques

```bash
python manage.py collectstatic --noinput
```

### Étape 5 : Vérification

L'application est déjà ajoutée aux settings et URLs. Vérifiez :

**`wama/settings.py`** :
```python
INSTALLED_APPS = [
    # ...
    'wama.enhancer',  # ✓ Déjà ajouté
]
```

**`wama/urls.py`** :
```python
urlpatterns = [
    # ...
    path('enhancer/', include(('wama.enhancer.urls', 'enhancer'), namespace='enhancer')),  # ✓ Déjà ajouté
]
```

## 🚀 Utilisation

### Démarrer les Services

```bash
# Terminal 1 : Django
python manage.py runserver

# Terminal 2 : Celery Worker
celery -A wama worker -l info
# Sur Windows :
celery -A wama worker -l info --pool=solo
```

### Accéder à l'Interface

1. Ouvrir le navigateur : `http://localhost:8000/enhancer/`
2. Glisser-déposer une image ou vidéo
3. Choisir les paramètres :
   - **Modèle AI** : RealESR_Gx4 (rapide) ou RealESRGANx4 (qualité max)
   - **Débruitage** : Activer pour réduire le bruit
   - **Blend Factor** : 0 = 100% AI, 1 = 100% Original
4. Cliquer sur **"Démarrer le traitement"**
5. Attendre la fin du traitement
6. Télécharger le résultat

## 🎨 Modèles AI Disponibles

| Modèle | Échelle | VRAM | Vitesse | Qualité | Usage |
|--------|---------|------|---------|---------|-------|
| **RealESR_Gx4** | 4x | 2.5GB | ⚡⚡⚡ | ⭐⭐⭐ | Photos générales |
| **RealESR_Animex4** | 4x | 2.5GB | ⚡⚡⚡ | ⭐⭐⭐ | Anime/Manga |
| **BSRGANx2** | 2x | 0.75GB | ⚡⚡ | ⭐⭐⭐⭐ | Haute qualité 2x |
| **BSRGANx4** | 4x | 0.75GB | ⚡⚡ | ⭐⭐⭐⭐ | Haute qualité 4x |
| **RealESRGANx4** | 4x | 2.5GB | ⚡ | ⭐⭐⭐⭐⭐ | Qualité maximale |
| **IRCNN_Mx1** | 1x | 4GB | ⚡⚡ | - | Débruitage moyen |
| **IRCNN_Lx1** | 1x | 4GB | ⚡ | - | Débruitage fort |

### Recommandations

- **Débutant** : `RealESR_Gx4` (rapide, bon compromis)
- **Anime** : `RealESR_Animex4`
- **Qualité Max** : `RealESRGANx4` (lent mais excellent)
- **Léger** : `BSRGANx2` ou `BSRGANx4`
- **Photos bruitées** : activer le débruitage. Son modèle est tiré par sa tâche, au curseur de la card
  (2026-12-04, `ai_upscaler.image_denoiser`) : IRCNN par défaut, GaterV3 vers « Qualité » — deux fois
  plus fidèle au banc, une vingtaine de fois plus lent. ⚠ Sans effet sur une vidéo.

## ⚙️ Configuration Avancée

### Tiling pour Grandes Images

Le système utilise automatiquement le tiling pour les grandes images :
- **Auto** : Taille calculée selon VRAM du modèle (512 ou 1024px)
- **Manuel** : Définir `tile_size` dans le modèle Enhancement

### Multi-GPU

Pour utiliser un GPU spécifique (si vous avez plusieurs GPUs) :

```python
# Dans ai_upscaler.py
upscaler = AIUpscaler(model_name='RealESR_Gx4', device_id=1)  # GPU #1
```

### Paramètres par Défaut

Les utilisateurs peuvent définir leurs paramètres par défaut via l'interface ou en base de données :
- `default_ai_model` : Modèle utilisé par défaut
- `default_denoise` : Activer/désactiver le débruitage
- `default_blend_factor` : Facteur de mélange par défaut

## 📊 Performances

### Images (GPU GTX 1660 Ti)

| Résolution | Modèle | Temps | Output |
|------------|--------|-------|--------|
| 512x512 | RealESR_Gx4 | ~2s | 2048x2048 |
| 1920x1080 | RealESR_Gx4 | ~8s | 7680x4320 |
| 1920x1080 | RealESRGANx4 | ~15s | 7680x4320 |
| 4096x4096 | BSRGANx2 | ~25s | 8192x8192 |

### Vidéos

| Vidéo | Frames | Modèle | Temps |
|-------|--------|--------|-------|
| 720p 30fps 10s | 300 | RealESR_Gx4 | ~5 min |
| 1080p 30fps 30s | 900 | BSRGANx2 | ~10 min |

**Note** : Performances dépendent de :
- Puissance GPU
- Résolution
- Modèle choisi
- VRAM disponible

## 🐛 Dépannage

### Problème : Modèle non trouvé

```
Model file not found: /path/to/RealESR_Gx4_fp16.onnx
```

**Solution** :
1. Le model manager dit-il le modèle installé ? Sinon : « Installer » (ou
   `python manage.py pull_model enhancer:<id>`)
2. Le dossier est `MODEL_PATHS['upscaling']['onnx']` (`AI-models/models/upscaling/onnx/`)
3. Vérifier les permissions de lecture

### Problème : ONNX Runtime Error

```
Failed to load model: DML execution provider not available
```

**Solution** :
```bash
pip uninstall onnxruntime onnxruntime-gpu
pip install onnxruntime-directml  # Windows
# OU
pip install onnxruntime-gpu  # Linux avec CUDA
```

### Problème : Out of Memory

```
CUDA out of memory
```

**Solution** :
1. Utiliser un modèle plus léger : `BSRGANx2` ou `BSRGANx4`
2. Réduire `tile_size` dans le code
3. Fermer d'autres applications utilisant le GPU
4. Traiter des images/vidéos plus petites

### Problème : FFmpeg non trouvé

```
[Errno 2] No such file or directory: 'ffmpeg'
```

**Solution** :
```bash
# Ubuntu/Debian
sudo apt-get install ffmpeg

# macOS
brew install ffmpeg

# Windows
# Télécharger depuis https://ffmpeg.org/download.html
# Ajouter au PATH
```

### Problème : Traitement très lent

**Solutions** :
1. Vérifier que le GPU est utilisé (pas le CPU)
2. Utiliser un modèle plus rapide (`RealESR_Gx4`)
3. Réduire la résolution source
4. Vérifier que DirectML/CUDA est bien configuré

## 🔧 Développement

### Structure du Code

```
wama/enhancer/
├── models.py           # Enhancement, AudioEnhancement, UserSettings, lots
├── params.py           # Schémas déclaratifs MEDIA / AUDIO (modales, volets, chips, curseur)
├── views.py            # Vues HTTP (image/vidéo + audio/*)
├── urls.py             # Routing
├── tasks.py            # GLU des tâches — squelette commun `task_skeleton.run_item_task`
├── backends/           # ROUTES nature → callable au contrat commun « fichier » (2026-09-21)
│   ├── media_backend.py    # enhance_image / enhance_video (moteur : common/backends/ai_upscaler ; vidéo : common/utils/video_render)
│   └── audio_backend.py    # enhance_audio (par la clé du modèle : audio_enhancement_base.restore_audio)
├── utils/
│   ├── auto_model.py       # Déclarations du tirage « auto » (domaines, facteur, NFE)
│   └── model_config.py     # ENHANCER_MODELS (descriptions, fichiers déclarés + origine)
├── tests.py            # Résolution auto, NFE, contrat des routes, glu, vues
├── templates/
│   └── enhancer/
│       ├── base.html
│       └── index.html
└── static/
    └── enhancer/
        └── js/index.js, audio-enhancer.js

AI-models/models/upscaling/onnx/  # Poids ONNX (`settings.MODEL_PATHS['upscaling']['onnx']`)
```

### API Endpoints

```
POST /enhancer/upload/              # Upload fichier
POST /enhancer/start/<id>/          # Démarrer traitement
GET  /enhancer/progress/<id>/       # Obtenir progression
GET  /enhancer/download/<id>/       # Télécharger résultat
POST /enhancer/delete/<id>/         # Supprimer
POST /enhancer/settings/<id>/ # Modifier paramètres
POST /enhancer/start_all/           # Démarrer tous
POST /enhancer/clear_all/           # Tout effacer
GET  /enhancer/download_all/        # Télécharger tout (ZIP)
```

### Tests

```bash
# Test du worker
python manage.py shell
>>> from wama.enhancer.tasks import enhance_media
>>> enhance_media.delay(1)  # Enhancement ID 1

# Test de l'upscaler (moteur au substrat)
python manage.py shell
>>> from wama.common.backends.ai_upscaler import upscale_image_file
>>> upscale_image_file('input.jpg', 'output.jpg', model_name='RealESR_Gx4')

# Tests de l'app (CPU)
python manage.py test wama.enhancer --keepdb
```

## 📝 TODO / Améliorations Futures

- [x] Support CUDA natif pour Linux — `onnx_providers` met `CUDAExecutionProvider` en tête
  (`wama/common/utils/onnx_utils.py:35`), utilisé par `AIUpscaler` (`ai_upscaler.py:271-272`) ;
  coché le 2026-10-31
- [ ] Batch processing optimisé
- [ ] Aperçu avant/après
- [ ] Crop & Enhance (améliorer une zone)
- [ ] Support H.265, VP9, AV1 pour vidéos
- [ ] Hardware encoding (NVENC, AMF, QSV)
- [ ] Modèles personnalisés
- [ ] API REST complète
- [ ] Webhook notifications

## 📚 Ressources

- **QualityScaler** : https://github.com/Djdefrag/QualityScaler
- **Real-ESRGAN** : https://github.com/xinntao/Real-ESRGAN
- **ONNX Runtime** : https://onnxruntime.ai/
- **DirectML** : https://github.com/microsoft/DirectML

## 📄 License

Cette application suit la même licence que WAMA.

QualityScaler est sous licence MIT.

## 🙏 Crédits

- **Djdefrag** pour [QualityScaler](https://github.com/Djdefrag/QualityScaler)
- **Tencent** pour Real-ESRGAN
- **cszn** pour BSRGAN
- **Microsoft** pour ONNX Runtime et DirectML

---

**Bon upscaling ! 🚀✨**
