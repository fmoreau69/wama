# Code tiers des moteurs vendorisés

Ce dossier reçoit les **dépôts tiers clonés** que certains backends exécutent en sous-processus —
des MOTEURS livrés comme du code source, pas comme un paquet PyPI. Il vit à côté des backends
(`wama/common/backends/`) parce que c'est là que WAMA les consomme, mais **rien ici n'est du
code WAMA** et **rien ici n'est importé** : le backend pousse le dossier sur le `PYTHONPATH`
d'un sous-processus, c'est tout.

**La déclaration de chaque moteur vit dans son manifeste** `manifests/libraries/<moteur>.json`
(`body.install.vendor` : dépôt, commit, correctif) — la table ci-dessous n'en est qu'un repère.

| moteur | dépôt | commit épinglé | correctif | backend |
|---|---|---|---|---|
| `musetalk` | `TMElyralab/MuseTalk` | `0a89dec` (2025-09-26) | `patches/musetalk_local_2026-09-07.diff` | `musetalk_backend.py` |
| `codeformer` | `sczhou/CodeFormer` | `b33cc7d` (2025-11-18) | — | `codeformer_backend.py` |
| `triposr` | `VAST-AI-Research/TripoSR` | `107cefd` (2026-06-04) | `patches/triposr_pymcubes_lazy_rembg.diff` | `image_to_3d_backend.py` |
| `trellis2` | `microsoft/TRELLIS.2` | `75fbf01` | `patches/trellis2_local.diff` | `trellis2_backend.py` (photo → objet 3D, 2026-12-30) ; requiert quatre extensions CUDA (`cumesh`, `flex_gemm`, `nvdiffrast`, `o_voxel`), construites avec `cuda_toolchain` |
| `pixal3d` | `TencentARC/Pixal3D` | `f7cf384` | `patches/pixal3d_local.diff` | `pixal3d_backend.py` (photo → objet 3D, bâti sur TRELLIS.2, 2026-12-30) ; mêmes extensions, et `naf` |
| `naf` | `valeoai/NAF` | `37f2dfc` | `patches/naf_torch_attention.diff` | requis par `pixal3d` (descripteurs de la photo agrandis) ; l'attention de torch y remplace `natten` |
| `skintokens` | `VAST-AI-Research/SkinTokens` | `273b691` | `patches/skintokens_local.diff` | `skintokens_backend.py` (squelette d'un objet 3D, 2026-12-30) ; son paquet `src` y devient `skintokens` : `naf` a un paquet du même nom |
| `mapanything` | `facebookresearch/map-anything` | `b9e220c` | — | `mapanything_backend.py` (photos → lieu 3D en mètres, 2026-12-30) ; requiert `uniception` |
| `uniception` | `castacks/UniCeption` | `802ebc1` (v0.1.7) | `patches/uniception_local_dinov2.diff` | requis par `mapanything` ; son paquet PyPI poserait un dossier `scripts` à la racine du venv |
| `yue` | `multimodal-art-projection/YuE` | `18a07bb` | — | `yue2_3b_backend.py` (`ENGINE = "yue"`, `VENDORED = True`, l.117/125) |
| `copisteria` | `kobimusic/copisteria` | `c685f28` (2026-10-29) | — | `copisteria_backend.py` (lecture de partition imprimée, 2026-11-06 ; disposition `src/`) |
| `benchpdf2md` | `ld-lab-pulsia/benchpdf2md` | `ceab154` (2026-02-25) | — | aucun : c'est le CORRECTEUR du banc de lecture fr-bench-pdf2md, importé par le protocole `ocr` de `model_manager/services/bench.py` (`library.import_vendored`, 2026-12-05) ; requiert `Unidecode` et `html-to-markdown` (PyPI) et `vlmparse` |
| `vlmparse` | `ld-lab-pulsia/vlmparse` | `718420b` (étiquette v0.1.8) | — | aucun : requis par `benchpdf2md`, dont le test de tableau importe `vlmparse/clients/pipe_utils/html_to_md_conversion.py` (n'importe que bs4 et html-to-markdown ; le paquet PyPI aurait tiré docker, openai…) |

| `mpfb` | `makehumancommunity/mpfb2` | `d0a32e5` (étiquette v2.0.18) | — | `mpfb_backend.py` (personnages 3D, 2026-12-26) ; extension de Blender, requiert `blender` ; disposition `src/` |

*(Ligne `yue` ajoutée le 2026-10-31, mesurée : `manifests/libraries/yue.json:27-31`.)* ⚠ Le
manifeste `manifests/libraries/libretranslate.json:41-45` déclare lui aussi un `vendor`
(`LibreTranslate/LibreTranslate` @ `89e8a56`), mais aucun backend ne déclare `VENDORED = True`
pour lui (relevé : seuls `musetalk`, `codeformer`, `image_to_3d` et `yue2_3b` le portent ;
`copisteria` depuis le 2026-11-06) — il n'est donc pas listé ici.

## Règles

- **Les sous-dossiers sont gitignorés** (`wama/common/backends/vendor/*/`) : le dépôt ne
  grossit pas. Seul ce README est versionné.
- **Installés par la route `library`, voie vendor** (ROADMAP D-a, 2026-09-30) :
  `python manage.py install_library <moteur>` (plan) puis `--allow --apply` (décision humaine) —
  clone AU COMMIT, correctif appliqué, état constaté. Les scripts
  `wama/avatarizer/setup_avatarizer.sh` et `tools/setup_triposr.sh` ne font plus qu'appeler
  cette route. Le nom du sous-dossier est le nom du MOTEUR (`BaseModelBackend.ENGINE`, qui
  déclare `VENDORED = True`), et la racine est DÉCLARÉE une fois dans `settings.py`
  (`BACKEND_VENDOR_DIR`) — jamais recalculée depuis un paquet Python.
- **Un moteur qui importe le code d'AUTRES dépôts** (2026-11-13, SAM Audio : `dacvae`,
  `perception_models`… tirés par `git+`) : chaque dépôt est sa PROPRE librairie vendorisée (un
  dépôt, un commit), et le moteur la déclare dans le `requires` de son manifeste (`{kind:
  library, key}`). `install_library` installe les requises d'abord (un refus arrête tout, un
  `requires` circulaire aussi) ; `import_vendored` pose leurs clones sur le chemin, chacun à son
  `install.vendor.import_root` (`src` pour une disposition src/) ; `missing_packages` nomme un
  clone requis absent. Le rôle `librarian --repo` les trouve : une dépendance `git+` d'un dépôt
  GitHub entre au `requires` et se nomme dans ses notes (`--branch` pour la lire à sa branche).
- **Un programme publié en ARCHIVE** (2026-12-26, Blender) prend la seconde forme de la déclaration,
  `install.vendor.archive` (source déclarée, chemin, taille, empreinte) et `executable`
  (`WAMA_MANIFEST_SPEC`). Il ne vit pas ici mais sous `settings.PROGRAMS_DIR` (`tools/programs/`) :
  ses 6 600 fichiers doublaient tout parcours de `wama/`. Son dossier porte `.wama-archive.json` au
  lieu d'un `.git`. ⚠ Son dépliage prend plusieurs minutes sur `/mnt/d`.
- **Une extension de Blender** se lit par `git archive`, jamais par un lien vers son clone : Blender
  relirait ses fichiers un à un à travers `/mnt/d` (MPFB : plus de trois minutes, contre 0,4 s).
- **Pas de `__init__.py` ici** : la découverte de tests et le balayage du vivier (`glob('*.py')`,
  non récursif) n'y entrent pas.
- 🔴 **Ne jamais corriger un clone à la main sans exporter le correctif** : la route REFUSE
  d'installer par-dessus une modification locale que le manifeste n'explique pas, et la nomme.
  Le geste : `git -C <clone> diff > patches/<moteur>_<objet>.diff`, puis le déclarer dans
  `install.vendor.patch`. C'est ce qui était arrivé à MuseTalk (7 fichiers corrigés le 07/09,
  réappliqués par rien jusqu'au 30/09).
- Les POIDS ne vivent pas ici : `AI-models/models/lipsync/{musetalk,codeformer}/` (CodeFormer y
  pointe par symlinks absolus depuis `codeformer/weights/`). Ceux de CodeFormer sont DÉCLARÉS par
  l'app (`avatarizer/utils/model_config.CODEFORMER_FILES` : les quatre fichiers que ce code lit,
  chacun avec son origine — version épinglée — et son empreinte) et s'installent par le catalogue — bouton « Installer »,
  `python manage.py pull_model avatarizer:codeformer` (la même demande, `request_install`) ou le
  marcheur `install_requires avatarizer --apply` (2026-10-10) ; jamais par le script de
  téléchargement du dépôt cloné, qui écrit dans le répertoire COURANT.
