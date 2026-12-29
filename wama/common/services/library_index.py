"""
Index des librairies TIERCES réellement utilisées par le code WAMA — brique de MESURE.

Deux consommateurs, une seule mesure (règle « zéro duplication ») :
  • `manage.py library_candidates` : propose les candidats au semis du corpus `library` ;
  • `builtin/app.py::extract_app`  : remplit la jambe `app → library` de `requires`.

Ce module **ne peuple rien** et n'écrit nulle part. Le semis au corpus passe par la route
(`manage.py manifest_export --kind library <clé>`, SPEC §7.4-3). Son CRITÈRE est une décision de
Fabien (2026-11-06) : toute distribution que le code WAMA IMPORTE est au registre — `unseeded()`
doit être vide (`tests_manifest_library.EveryImportedLibraryIsSeededTest`). Les dépendances
TRANSITIVES n'y entrent pas : `venv_linux` contient ~575 distributions, que le code n'importe pas.

Méthode : AST sur les sources (pas d'exécution, pas d'import), puis `packages_distributions()`
pour passer du nom de MODULE au nom de DISTRIBUTION (`cv2` → `opencv-python`) — la confusion
entre les deux est la source d'erreur classique de ce genre d'inventaire.
"""
from __future__ import annotations

import ast
import logging
import sys
from functools import lru_cache
from pathlib import Path

from wama.common.file_cache import FileCache, file_stamp

logger = logging.getLogger(__name__)

#: Racines de code WAMA à analyser (relatives à BASE_DIR) — les trois mondes (`AGENTS.md`, « un
#: monde n'est pas un sous-dossier du substrat ») ; `wama_data` en manquait jusqu'au 2026-11-06.
RACINES = ('wama', 'wama_lab', 'wama_data')

#: Paquets internes : jamais des librairies tierces.
INTERNES = {'wama', 'wama_lab', 'wama_data'}

#: ⚠ `wama_lab/face_analyzer` embarque SES PROPRES venv (14 227 + 495 fichiers .py). Sans cette
#: exclusion, l'inventaire remonte les imports de site-packages (`AppKit`, `Carbon`…) et compte
#: 15 336 fichiers au lieu de ~614. Tout parcours AST de l'arbre doit reprendre cette liste.
EXCLUS = {'migrations', '__pycache__', 'venv', 'venv_win', 'venv_linux', 'venvs',
          'site-packages', 'node_modules', '.git', 'staticfiles'}



def _base_dir() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR)


def _app_de(chemin: Path, base: Path) -> str | None:
    """
    'wama/transcriber/views.py' → 'transcriber' ; hors app → None.

    `len(parts) >= 3` est nécessaire : sans ce test, les fichiers à la RACINE du paquet
    (`wama/celery.py`, `wama/apps.py`, `wama/views.py`) sont pris pour des noms d'apps et
    polluent la colonne APPS de l'inventaire.
    """
    try:
        parts = chemin.relative_to(base).parts
    except ValueError:
        return None
    return parts[1] if len(parts) >= 3 and parts[0] in RACINES else None


#: Imports par fichier, gardés sur l'empreinte du fichier (`common/file_cache.py`) : la jambe
#: backends d'`extract_app` relit les modules de backends à CHAQUE extraction.
_IMPORTS = FileCache()


def _modules_du_fichier(chemin: Path) -> frozenset[str]:
    """Modules top-level importés par un fichier (imports globaux ET locaux)."""
    try:
        return _IMPORTS.get(chemin, _lire_modules)
    except OSError:
        return frozenset()   # un fichier illisible ne doit jamais casser l'inventaire


def _lire_modules(chemin: Path) -> frozenset[str]:
    try:
        arbre = ast.parse(chemin.read_text(encoding='utf-8', errors='replace'))
    except (SyntaxError, ValueError, OSError):
        return frozenset()
    out: set[str] = set()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            out.update(a.name.split('.')[0] for a in n.names)
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            out.add(n.module.split('.')[0])
    return frozenset(out)


_DISTRIBUTIONS: tuple = ((), None)


def _distributions() -> dict:
    """`importlib.metadata.packages_distributions()` (module → distributions), mis en cache.

    ~3,8 s par appel ici (76 000 `stat` dans `site-packages`), et il était appelé à CHAQUE
    extraction de manifeste (mesuré le 2026-09-14). Gardé tant que les dossiers d'installation
    n'ont pas bougé : installer, mettre à jour ou retirer une distribution y crée ou y efface un
    `*.dist-info`, ce qui change la date du DOSSIER — l'empreinte le voit.
    """
    global _DISTRIBUTIONS
    import importlib.metadata as im
    empreinte = tuple((p, file_stamp(p)) for p in sys.path
                      if p and p.rstrip('\\/').endswith(('site-packages', 'dist-packages')))
    if _DISTRIBUTIONS[1] is None or _DISTRIBUTIONS[0] != empreinte:
        _DISTRIBUTIONS = (empreinte, im.packages_distributions())
    return _DISTRIBUTIONS[1]


def code_files():
    """Les fichiers Python du code WAMA, ceux dont les imports disent ce que WAMA utilise.

    Les trois racines (`RACINES`), hors `EXCLUS` — et hors du code tiers VENDORISÉ sous
    `settings.BACKEND_VENDOR_DIR` (2026-11-06) : la route `vendor` y clone des moteurs entiers
    (ACE-Step : 413 fichiers), dont les imports sont LEURS dépendances — gradio, loguru, mlx… —, pas
    des usages de WAMA ; la librairie vendorisée est elle-même au registre. Les compter les
    attribuait à `common` et en faisait des candidats au semis.

    Et hors des JUMELLES du bac à sable (2026-12-01) : des copies non versionnées de leur source,
    dont les imports figés au jour de la copie ne disent rien de ce que WAMA utilise — leur source
    est mesurée. Vécu au retrait de PyPDF2 : la copie de l'ancien lecteur du synthesizer, que rien
    n'importe plus dans `synthesizer_01`, gardait la librairie « importée sans distribution ».
    """
    from django.conf import settings

    from wama.common.sandbox import sandbox_labels

    import os

    base = _base_dir()
    vendor = getattr(settings, 'BACKEND_VENDOR_DIR', None)
    vendor = Path(vendor) if vendor else None
    twins = set(sandbox_labels())
    # Les dossiers écartés sont ÉLAGUÉS du parcours, jamais lus puis filtrés (2026-12-15) : le code
    # vendorisé seul compte des milliers de fichiers, et chaque `stat` coûte sur `/mnt/d` — 43 s
    # mesurées pour la garde des appels d'outils, qui lit ce parcours.
    for root in RACINES:
        for folder, subfolders, files in os.walk(base / root):
            here = Path(folder)
            depth = len(here.relative_to(base).parts)
            subfolders[:] = sorted(
                d for d in subfolders
                if d not in EXCLUS and not (depth == 1 and d in twins)
                and not (vendor is not None and here / d == vendor))
            for name in sorted(files):
                if name.endswith('.py'):
                    yield here / name


@lru_cache(maxsize=1)
def scan_imports() -> dict[str, dict]:
    """
    Distribution PyPI → {'modules': [...], 'apps': [...]}.

    Mis en cache : `extract_app` est appelé pour les 10 apps d'affilée (roundtrip, export) et
    re-scanner l'arbre à chaque fois serait absurde.
    """
    base = _base_dir()
    par_module: dict[str, set[str]] = {}

    for chemin in code_files():
        # Un script exécuté DANS un autre programme (Blender, 2026-12-26) importe les modules de CE
        # programme (`bpy`, `mathutils`…) : aucun environnement de WAMA ne les porte.
        if chemin.parent.name == 'program_scripts':
            continue
        app = _app_de(chemin, base)
        for m in _modules_du_fichier(chemin):
            if m in INTERNES or m in sys.stdlib_module_names or m.startswith('_'):
                continue
            par_module.setdefault(m, set())
            if app:
                par_module[m].add(app)

    mapping = _distributions()

    resultat: dict[str, dict] = {}
    for module, apps in par_module.items():
        for dist in mapping.get(module) or ():
            e = resultat.setdefault(dist, {'modules': set(), 'apps': set()})
            e['modules'].add(module)
            e['apps'].update(apps)
    # `non_resolus` : modules sans distribution connue (code vendoré, submodule, dep optionnelle
    # absente du venv). On les EXPOSE au lieu de les deviner — « null plutôt que plausible ».
    resultat['__non_resolus__'] = {
        'modules': {m for m in par_module if not mapping.get(m)}, 'apps': set()}
    return {k: {'modules': sorted(v['modules']), 'apps': sorted(v['apps'])}
            for k, v in resultat.items()}


@lru_cache(maxsize=1)
def declarees() -> frozenset[str]:
    """Distributions déclarées dans les `requirements*.txt` (nom normalisé PyPI)."""
    base = _base_dir()
    out: set[str] = set()
    for f in sorted(base.glob('requirements*.txt')):
        for ligne in f.read_text(encoding='utf-8', errors='replace').splitlines():
            ligne = ligne.split('#')[0].strip()
            if not ligne or ligne.startswith('-'):
                continue
            name = _distribution_name(ligne)
            if name:
                out.add(_normalise(name))
    return frozenset(out)


def _normalise(nom: str) -> str:
    """PEP 503 : les noms de distribution sont insensibles à la casse et à -/_/. — une SUITE de ces
    séparateurs vaut un tiret. Par `packaging.utils.canonicalize_name`, la lecture de la route
    d'installation et du manifeste (`spec_distribution`) : jusqu'au 2026-12-16 (revérification),
    celle-ci remplaçait caractère par caractère, et une acceptation nommée `Foo__Bar` ne désignait
    pas la distribution `foo-bar` que les ruptures nomment."""
    from packaging.utils import canonicalize_name
    return canonicalize_name(nom.strip())


@lru_cache(maxsize=1)
def platform_libraries() -> frozenset[str]:
    """Le SOCLE PLATEFORME (strate 1, SPEC §7.4) — les librairies que leur manifeste DÉCLARE
    `platform` (`identity.role`) : le contrat d'exécution commun à toutes les apps, PAS une
    dépendance de workload. Elles ne se citent JAMAIS dans le `requires` d'une app ni d'un modèle
    (même semées) — la plateforme n'est pas une dépendance de l'application (cf. k8s/Backstage).

    Lue aux déclarations depuis le 2026-11-17 (Fabien : « passer schéma-driven et retirer la liste
    en dur ») : c'était une liste écrite ici (`SOCLE_PLATEFORME`, cinq noms), qu'un second
    vocabulaire — le rôle déclaré — doublait. Ranger une librairie au socle se fait donc à son
    manifeste ; c'est une décision d'ARCHITECTURE, pas un réglage. (torch/transformers n'y sont
    PAS : capacités ML citées là où elles sont importées — la génération de backends en a besoin.)"""
    from wama.common.manifests.corpus import corpus_manifests
    platform = set()
    for path, manifest in corpus_manifests('library'):
        if ((manifest.get('body') or {}).get('identity') or {}).get('role') == 'platform':
            platform.add(_normalise(manifest.get('key') or path.stem))
    return frozenset(platform)


@lru_cache(maxsize=1)
def semees() -> frozenset[str]:
    """Clés déjà semées au corpus `manifests/libraries/*.json` (nom normalisé)."""
    from wama.common.manifests.corpus import corpus_folder
    dossier = corpus_folder('library')
    if not dossier.is_dir():
        return frozenset()
    return frozenset(_normalise(p.stem) for p in dossier.glob('*.json'))


def candidats() -> list[dict]:
    """
    Inventaire trié : une ligne par distribution tierce importée par le code WAMA.

    Chaque ligne porte sa PROVENANCE, pour que la décision de semis soit informée et non devinée.
    """
    import importlib.metadata as im

    scan = scan_imports()
    decl, sem = declarees(), semees()
    out = []
    for dist, info in scan.items():
        if dist == '__non_resolus__':
            continue
        norm = _normalise(dist)
        try:
            version = im.version(dist)
        except Exception:
            version = ''
        out.append({
            'dist': dist,
            'version': version,
            'declaree': norm in decl,
            'semee': norm in sem,
            'socle': norm in platform_libraries(),
            'apps': info['apps'],
            'modules': info['modules'],
            'nb_apps': len(info['apps']),
        })
    # Les plus transverses d'abord : une lib utilisée par 6 apps est plus probablement une
    # capacité structurante qu'une lib utilisée par une seule.
    out.sort(key=lambda c: (-c['nb_apps'], c['dist'].lower()))
    return out


def non_resolus() -> list[str]:
    """Modules tiers importés dont aucune distribution n'est connue (à inspecter à la main)."""
    return sorted(scan_imports().get('__non_resolus__', {}).get('modules', []))


def _served_file_world(path: Path, base: Path):
    """Le monde du code SERVI qu'est `path` — celui de l'app Django qui le contient
    (`app_registry.app_world`, sinon transverse) ; None pour un fichier de test, qui ne dit rien de
    l'usage. Aucun dossier de monde n'est cité ici : c'est l'app qui déclare le sien. Un fichier de
    test se reconnaît par la lecture commune (`sandbox.is_test_module`)."""
    from django.apps import apps

    from wama.common.app_registry import app_world
    from wama.common.sandbox import is_test_module
    rel = path.relative_to(base)
    if is_test_module(rel.parts):
        return None
    module = '.'.join(rel.with_suffix('').parts)
    config = apps.get_containing_app_config(module)
    return (app_world(config.label) if config else None) or 'transverse'


@lru_cache(maxsize=1)
def _served_module_worlds() -> dict:
    """Module tiers importé → les mondes du code SERVI qui l'importe (tests exclus)."""
    base = _base_dir()
    worlds: dict = {}
    for path in code_files():
        world = _served_file_world(path, base)
        if world is None:
            continue
        for module in _third_party(_modules_du_fichier(path)):
            worlds.setdefault(module, set()).add(world)
    return worlds


def distribution_modules(dist: str, environment: str = '') -> frozenset[str]:
    """Les noms d'import qu'une distribution INSTALLÉE fournit — la règle de
    `importlib.metadata.packages_distributions`, appliquée à CETTE distribution seule : son
    `top_level.txt`, sinon les noms de tête de ses fichiers. Vide si elle n'est pas installée.
    Lue dans le processus, ou dans l'ENVIRONNEMENT nommé (`environment_distribution`).

    Pourquoi pas `_distributions()` : sa table lit les fichiers de TOUTES les distributions — 71 s
    dans un processus neuf sous WSL (mesuré le 2026-11-17) —, et l'extraction d'UNE librairie la
    payait pour son monde, dans le geste « Valider » d'une proposition (délai gunicorn : 120 s)."""
    import importlib.metadata as im
    if environment:
        found = environment_distribution(dist, environment)
        if found is None:
            return frozenset()
    else:
        try:
            found = im.distribution(dist)
        except im.PackageNotFoundError:
            return frozenset()
    return modules_of(found)


def modules_of(found) -> frozenset[str]:
    """Les noms d'import d'une distribution LUE (objet `importlib.metadata`) — la règle de
    `distribution_modules`, pour qui tient déjà la distribution (le dossier d'essai d'une pile,
    `environment_builder.try_stack`)."""
    import inspect
    declared = (found.read_text('top_level.txt') or '').split()
    if declared:
        return frozenset(declared)
    names = set()
    for file in found.files or ():
        top, *rest = file.parts
        names.add(top if rest else (inspect.getmodulename(file) or str(file)))
    return frozenset(n for n in names if '.' not in n)


def distribution_extensions(dist: str, environment: str = '') -> frozenset[str]:
    """Les modules COMPILÉS d'une distribution installée, en noms d'import pointés
    (`xtcocotools._mask`) — ses fichiers `*.cpython-*.so`, `*.abi3.so`, `*.pyd` sous un chemin de
    paquet. C'est la part d'une distribution qui dépend de ce contre quoi elle a été CONSTRUITE (numpy,
    torch, Python) : mesuré le 2026-12-09, xtcocotools 1.14.3 réinstallée depuis une roue que pip
    gardait en cache, construite contre numpy 1, s'importait par son nom et cassait à
    `xtcocotools.coco` (« numpy.dtype size changed ») sous numpy 2.3.5. Vide si elle n'en a pas."""
    import importlib.metadata as im
    import re
    if environment:
        found = environment_distribution(dist, environment)
    else:
        try:
            found = im.distribution(dist)
        except im.PackageNotFoundError:
            found = None
    # Un module d'extension porte l'étiquette de l'interpréteur (`.cpython-312-x86_64-linux-gnu.so`,
    # `.abi3.so`, `.cp312-win_amd64.pyd`) ; une bibliothèque partagée nue (`torch/lib/libtorch.so`)
    # n'est pas un module, elle ne s'importe pas.
    extension = re.compile(r'(\w+)\.(?:cpython-[^.]+|abi3)\.so|(\w+)(?:\.cp\d+-[^.]+)?\.pyd')
    names = set()
    for file in (found.files or ()) if found is not None else ():
        match = extension.fullmatch(file.name)
        parts = [*file.parts[:-1], match.group(1) or match.group(2)] if match else []
        if parts and all(part.isidentifier() for part in parts):
            names.add('.'.join(parts))
    return frozenset(names)


def served_worlds(dist: str) -> set:
    """Les mondes du code SERVI qui importe la distribution `dist` (tests exclus)."""
    table = _served_module_worlds()
    return set().union(*(table.get(module, ()) for module in distribution_modules(dist)))


def measured_world(dist: str) -> str:
    """Le MONDE d'une librairie, MESURÉ (2026-11-17) : celui du code servi qui l'importe quand il
    n'y en a qu'un et que ce n'est pas le substrat (une librairie de l'app Lab qui lit les ROS bags :
    `lab`), sinon `transverse`. Un usage, donc une mesure, jamais une déclaration : la frontière du
    kind `library` interdit d'y écrire l'usage qu'une app en fait (SPEC §7.1) — c'est le code qui le
    dit, et `manifest_export --check` voit la dérive quand il change."""
    worlds = served_worlds(dist)
    return next(iter(worlds)) if len(worlds) == 1 else 'transverse'


def unseeded() -> list[str]:
    """Distributions que le code WAMA importe et que le corpus ne porte pas — attendu : aucune
    (décision de Fabien, 2026-11-06 : une librairie utilisée par WAMA est au registre).

    Une distribution dont CHAQUE module importé est déjà fourni par une distribution semée n'en
    est pas une : c'est une variante (`opencv-contrib-python` à côté d'`opencv-python`, la variante
    retenue le 2026-11-02) ou une installation masquée (`phonemizer-fork`, dont les fichiers ont
    été recouverts par ceux de `phonemizer`). Le socle n'est pas exclu : semé, il reste hors de tout
    `requires` (`librairies_de`).
    """
    sem, mapping = semees(), _distributions()
    out = []
    for dist, info in scan_imports().items():
        if dist == '__non_resolus__' or _normalise(dist) in sem:
            continue
        if all(any(_normalise(d) in sem for d in (mapping.get(m) or ())) for m in info['modules']):
            continue
        out.append(dist)
    return sorted(out)


def librairies_de(app_id: str) -> list[str]:
    """
    Librairies à citer dans le `requires` du manifeste de l'app `app_id`.

    RÈGLE (trois conditions, toutes nécessaires) :
      1. l'app IMPORTE réellement la distribution (fait mesuré, pas déclaré) ;
      2. la distribution est SEMÉE au corpus (décision humaine explicite) ;
      3. elle n'est PAS du SOCLE PLATEFORME (strate 1 : Django/celery/… — contrat d'exécution
         commun, jamais une dépendance de workload, même si quelqu'un la semait un jour).

    La condition 2 n'est pas une précaution de style : `ingest.valider()` traite une référence
    `requires` pendante comme une ERREUR de manifeste. Citer une librairie non semée rendrait
    donc invalides les 10 manifestes d'apps d'un coup.
    """
    sem = semees()
    return sorted(
        c['dist'] for c in candidats()
        if app_id in c['apps'] and _normalise(c['dist']) in sem
        and _normalise(c['dist']) not in platform_libraries()
    )


def librairies_des_backends(catalog_keys) -> list[str]:
    """
    Librairies que les MODÈLES d'une app exigent — par le lien modèle → backend → paquets.

    POURQUOI UNE 2ᵉ JAMBE (2026-09-07) : `librairies_de` mesure ce que le DOSSIER de l'app importe.
    Depuis que les backends vivent au substrat (`wama/common/backends/`), c'est `common` qui
    importe torch, diffusers ou soundfile — et les 8 manifestes d'apps à backends ont perdu leurs
    librairies au premier `manifest_export`. Or ce que l'app exige n'a pas changé : ses modèles
    tournent sur ces librairies. La dépendance passe donc par le lien DÉCLARÉ — le modèle porte
    son moteur, le backend résolu déclare ses paquets (`REQUIRED_PACKAGES`, noms d'import ;
    `PIP_PACKAGES`, noms de distribution) — et non par l'emplacement d'un fichier.

    Mêmes trois conditions que `librairies_de` : distribution INSTALLÉE (sinon on ne sait pas la
    nommer), SEMÉE au corpus, hors SOCLE. La résolution est CIBLÉE (un import par backend, à la
    demande) — jamais un balayage.
    """
    try:
        from wama.common.services.backend_inventory import resolvable_entries
        from wama.model_manager.models import AIModel
    except Exception:
        return []
    # Le vivier lu UNE fois pour toutes les clés : sans lui, chaque résolution relisait
    # l'inventaire — 48 fois pour les 48 modèles de l'anonymizer (mesuré le 2026-09-14).
    try:
        vivier = resolvable_entries()
    except Exception:
        vivier = None
    out = set()
    for row in AIModel.objects.filter(model_key__in=list(catalog_keys or ())):
        executor = model_executor(row, entries=vivier)
        if executor is None:
            continue
        # ① ce que le modèle exige par son EXÉCUTANT — la dérivation du manifeste de modèle,
        #    la même pour les deux (`model_libraries`) ;
        out.update(executor_libraries(executor))
        # ② pour un backend, ce que son MODULE importe réellement — même mesure AST que la 1ʳᵉ
        #    jambe, sur le bon fichier : `REQUIRED_PACKAGES` sert la disponibilité, pas
        #    l'exhaustivité (mesuré : l'audiocraft ne déclare que `audiocraft` et importe torch,
        #    soundfile, torchaudio). Pas pour un module `loaded_by` : une brique qui charge un
        #    modèle fait aussi autre chose (le banc importe ultralytics et transformers pour
        #    d'autres mesures que LPIPS) — son moteur déclaré dit ce que CE modèle exige.
        if isinstance(executor, type):
            source = getattr(sys.modules.get(executor.__module__), '__file__', None)
            if source:
                out.update(seeded_libraries(modules=_third_party(_modules_du_fichier(Path(source)))))
    return sorted(out)


def _third_party(modules) -> list[str]:
    """Les modules tiers d'un relevé d'imports (ni WAMA, ni la bibliothèque standard, ni privés)."""
    return [m for m in modules
            if m not in INTERNES and m not in sys.stdlib_module_names and not m.startswith('_')]


def _distribution_name(spec: str) -> str:
    """`pyannote.audio>=3.3.1` → `pyannote.audio` : le nom d'un spécificateur pip, sans extra,
    version ni marqueur — la lecture d'une ligne de `requirements*.txt` (`declarees`) comme d'un
    `PIP_PACKAGES` (`seeded_libraries`). Le `=` seul tolère une ligne de requirements mal écrite."""
    name = spec.split('[')[0]
    for sep in ('==', '>=', '<=', '~=', '!=', '>', '<', ';', '@', '='):
        name = name.split(sep)[0]
    return name.strip()


def seeded_libraries(distributions=(), modules=()) -> list[str]:
    """Clés du corpus `manifests/libraries/` que désignent des noms de DÉPENDANCE — le seul
    traducteur nom → librairie, que la jambe d'app et le manifeste de modèle partagent.

    Deux natures de nom, deux lectures, jamais confondues (la source d'erreur classique,
    en-tête de ce module) :
      • `distributions` — un nom ou un spécificateur pip (`PIP_PACKAGES`) : lu tel quel ;
      • `modules` — un nom d'IMPORT (`REQUIRED_PACKAGES`, un import mesuré) : traduit par les
        distributions INSTALLÉES qui le fournissent (`doctr` → `python-doctr`, `onnxruntime` →
        `onnxruntime-gpu` sur ce venv, `cv2` → `opencv-python`).
    Rendu sous la clé CANONIQUE du corpus : un `requires` cite le manifeste tel qu'il est semé
    (`pyannote-audio`), jamais la graphie d'un spécificateur (`pyannote.audio`) — une référence
    pendante invalide le manifeste entier (`ingest.valider`). Une distribution non semée ne se
    cite pas ; le SOCLE PLATEFORME jamais.
    """
    from wama.common.manifests.corpus import corpus_folder
    corpus = corpus_folder('library')
    canon = {_normalise(p.stem): p.stem for p in corpus.glob('*.json')} if corpus.is_dir() else {}
    dists = {_distribution_name(d) for d in distributions or ()}
    if modules:
        mapping = _distributions()
        for module in modules:
            dists.update(mapping.get(module.split('.')[0]) or ())
    return sorted(canon[n] for n in {_normalise(d) for d in dists if d}
                  if n in canon and n not in platform_libraries())


def engine_libraries(engine: str) -> list[str]:
    """Librairies semées que désigne un MOTEUR — « un moteur est une LIBRAIRIE » (registre
    `backends`), pour un modèle qu'aucun backend n'exécute (`loaded_by`).

    Dans l'ordre : le moteur se lit comme un nom d'IMPORT (`faster-whisper` → `faster_whisper`,
    `onnxruntime`, `doctr`) — c'est la distribution que le venv installe pour lui qui fait foi,
    pas une homonyme semée (`onnxruntime`, la version processeur, masque la version GPU) — puis
    comme un nom de distribution (`lpips`, `mediapipe`). Un moteur qui n'est pas une librairie
    par son nom (`torchscript` : `torch.jit.load`) se lit chez les backends qui le pilotent : les
    paquets qu'ils déclarent pour lui (`declared_engines`, inventaire statique). Vide si rien ne
    le nomme — le dire est l'affaire de la garde, jamais d'une supposition ici.
    """
    if not engine:
        return []
    found = (seeded_libraries(modules=[engine, engine.replace('-', '_')])
             or seeded_libraries(distributions=[engine]))
    if found:
        return found
    try:
        from wama.common.services.backend_inventory import declared_engines
        carrier = declared_engines().get(engine)
    except Exception:
        carrier = None
    return seeded_libraries(modules=getattr(carrier, 'packages', None) or ())


def model_executor(model, entries=None):
    """Ce qui EXÉCUTE `model` (ligne de catalogue, ou tout porteur de `composition`,
    `model_key`, `capabilities`) : la classe de backend que la porte commune résout
    (`backend_for_model`), ou, pour un modèle qu'une brique charge elle-même, son `runtime`
    déclaré (dict qui porte `loaded_by`). None : aucun exécutant connu."""
    runtime = ((getattr(model, 'composition', None) or {}).get('runtime') or {})
    if runtime.get('loaded_by'):
        return runtime
    try:
        from wama.common.backends.manager import backend_for_model
        return backend_for_model(model, entries)
    except Exception:
        return None


def executor_libraries(executor) -> list[str]:
    """Librairies semées qu'exige un exécutant de `model_executor`.

    Un BACKEND : les DEUX moitiés de son contrat — ce qu'il installe (`PIP_PACKAGES`, des noms
    de distribution) et ce qui doit s'importer pour qu'il soit disponible (`REQUIRED_PACKAGES`,
    des noms d'import). L'une seule ne suffit pas : Qwen3-ASR n'installe que `qwen-asr` (en
    `--no-deps`) et ne tourne qu'avec transformers, soundfile et librosa présents.
    Un module `loaded_by` : la librairie que nomme le moteur déclaré du modèle
    (`engine_libraries`)."""
    if executor is None:
        return []
    if isinstance(executor, dict):
        return engine_libraries(executor.get('engine') or '')
    return seeded_libraries(distributions=getattr(executor, 'PIP_PACKAGES', None) or (),
                            modules=getattr(executor, 'REQUIRED_PACKAGES', None) or ())


def model_libraries(model, entries=None) -> list[str]:
    """Librairies semées qu'exige UN modèle, par son exécutant déclaré — le `requires` de son
    manifeste (`builtin/model.py`) et la 1ʳᵉ moitié de la jambe backends d'une app."""
    return executor_libraries(model_executor(model, entries))


# ── Les distributions installées, et celles que tire une librairie du registre ───────────────
#
# MULTI-VENV (2026-12-06) : la question « qu'est-ce qui est installé ? » nomme toujours son
# ENVIRONNEMENT (`scripts/wama_services.sh`, `WAMA_ENVIRONMENTS`) — par défaut celui de
# RÉFÉRENCE, jamais le venv du processus qui pose la question. Un processus qui tourne dans
# l'environnement demandé lit son `sys.path` (comme avant) ; un autre environnement se lit dans
# son `site-packages`, par les métadonnées des distributions, sans lancer son Python — un venv
# Windows compris, lu depuis WSL. Sans cette règle, `manifest_export --check` lancé depuis
# venv_win déclarait de faux « périmés » (torch, transformers : `PROJECT_STATUS`, 13/08).

def environment_paths(environment: str = ''):
    """Où lire les distributions de `environment` (référence par défaut) : None = le `sys.path` de
    CE processus, qui tourne dans cet environnement ; sinon `[site-packages]` (vide : venv pas
    construit, rien d'installé)."""
    from wama.common.utils.service_supervision import (environment_site_packages,
                                                       process_environment,
                                                       reference_environment)
    environment = environment or reference_environment()
    if environment == process_environment():
        return None
    site = environment_site_packages(environment)
    return [str(site)] if site else []


def environment_distribution(dist: str, environment: str = ''):
    """La distribution `dist` installée dans `environment` (référence par défaut — objet
    `importlib.metadata`), ou None."""
    import importlib.metadata as im
    paths = environment_paths(environment)
    if paths is None:
        try:
            return im.distribution(dist)
        except im.PackageNotFoundError:
            return None
    return next(iter(im.distributions(name=dist, path=paths)), None)


def module_present(module: str, environment: str = '') -> bool:
    """Le module de tête `module` est-il déjà importable depuis les dossiers d'installation de
    `environment` (référence par défaut) — un paquet, un module `.py` ou compilé, quelle que soit la
    distribution qui l'a posé ?

    POURQUOI (2026-12-24, audio-separator) : il apporte `onnx-weekly`, qui pose le module `onnx` —
    celui qu'`onnx` 1.20.0 fournit déjà. Deux distributions d'un même module s'ÉCRASENT sans qu'aucune
    simulation de pip ne le voie (deux noms différents) : le défaut d'`onnxruntime` et
    d'`onnxruntime-gpu` (`patches/apply_patches.py`, 10)."""
    paths = environment_paths(environment)
    if paths is None:
        paths = [p for p in sys.path if p and p.rstrip('\\/').endswith(('site-packages', 'dist-packages'))]
    for root in _import_roots(paths):
        base = Path(root)
        if ((base / module).is_dir() or (base / f'{module}.py').is_file()
                or any(base.glob(f'{module}.*.so')) or any(base.glob(f'{module}.*.pyd'))):
            return True
    return False


def environment_version(dist: str, environment: str = ''):
    """La version de la distribution `dist` installée dans `environment` (référence par défaut),
    ou None."""
    import importlib.metadata as im
    paths = environment_paths(environment)
    if paths is None:
        try:
            return im.version(dist)
        except im.PackageNotFoundError:
            return None
    found = environment_distribution(dist, environment)
    return found.version if found else None


def distribution_origin(dist) -> str:
    """D'où vient une distribution INSTALLÉE (objet `importlib.metadata`) : '' quand elle vient d'un
    INDEX de paquets sous une version publique — PyPI, ce que la route `library` installe (nom + pin
    exact) —, sinon ce qui la désigne (2026-12-08, question de Fabien : pip n'est pas le seul mode) :
      • `git <adresse>@<commit>`, `dossier <adresse>`, `archive <adresse>` — l'installation par une
        adresse que pip consigne dans `direct_url.json` (PEP 610) : un dépôt à un commit, un dossier
        local (éditable ou non), un fichier d'archive ;
      • `version locale <version>` — une version PEP 440 à étiquette locale (`2.9.1+cu128`), qu'un
        index public ne publie jamais : elle vient d'un AUTRE index (download.pytorch.org).
    La route n'installe ces formes que DÉCLARÉES au manifeste (`install.origin`, figées : un commit,
    une roue à son empreinte, un index d'une source déclarée — `model_installer.origin_mismatch`
    confronte les deux, 2026-12-08) ; et la version publiée sur PyPI sous le même nom n'en est
    jamais la suite."""
    import json
    try:
        raw = dist.read_text('direct_url.json')
    except (OSError, ValueError):
        raw = None
    if raw:
        try:
            direct = json.loads(raw)
        except ValueError:
            direct = {}
        url = str(direct.get('url') or '')
        if 'vcs_info' in direct:
            commit = str((direct.get('vcs_info') or {}).get('commit_id') or '')
            return f"{(direct['vcs_info'] or {}).get('vcs') or 'vcs'} {url}" + (f"@{commit[:12]}" if commit else '')
        if 'dir_info' in direct:
            return f"dossier {url}"
        return f"archive {url}"
    version = dist.version or ''
    return f"version locale {version}" if '+' in version else ''


def environment_distributions(environment: str = '') -> list:
    """Les distributions installées dans `environment` (objets `importlib.metadata`)."""
    import importlib.metadata as im
    paths = environment_paths(environment)
    return list(im.distributions() if paths is None else im.distributions(path=paths))


def _import_roots(paths) -> list:
    """Les dossiers d'où s'importe un environnement lu de l'extérieur : son `site-packages`, et les
    dossiers qu'y ajoutent ses fichiers `.pth` (une installation éditable) — ce que `site` fait au
    démarrage de son Python. Les lignes `import …` d'un `.pth` (du code) ne se lisent pas."""
    roots = list(paths)
    for site in paths:
        for pth in sorted(Path(site).glob('*.pth')):
            try:
                lines = pth.read_text(encoding='utf-8', errors='replace').splitlines()
            except OSError:
                continue
            for line in lines:
                line = line.strip()
                if line and not line.startswith(('#', 'import ', 'import\t')):
                    folder = Path(line) if Path(line).is_absolute() else Path(site) / line
                    if folder.is_dir():
                        roots.append(str(folder))
    return roots


def environment_has_module(module: str, environment: str = '') -> bool:
    """Le module (de premier niveau) `module` s'importe-t-il dans `environment` (référence par
    défaut) ? `find_spec`, donc SANS l'importer : dans CE processus quand il tourne dans cet
    environnement, sinon dans les dossiers d'import de l'environnement (`_import_roots`)."""
    import importlib.machinery
    import importlib.util
    top = (module or '').split('.')[0]
    if not top:
        return False
    if top in sys.stdlib_module_names:
        return True                  # même Python dans chaque environnement (une photo du principal)
    paths = environment_paths(environment)
    try:
        if paths is None:
            return importlib.util.find_spec(top) is not None
        return bool(paths) and importlib.machinery.PathFinder.find_spec(top, _import_roots(paths)) is not None
    except (ImportError, ValueError):
        return False


def missing_modules(modules, environments=None, presence=None) -> list:
    """Les modules de `modules` qui manquent pour qu'un backend S'EXÉCUTE quelque part : [] dès qu'un
    environnement d'exécution les porte TOUS (`executing_environments` — un backend tourne dans UN
    environnement) ; sinon ceux qui manquent à celui de RÉFÉRENCE, où s'installe ce qui manque.

    LA réponse des trois chemins qui posent la question (le contrat `BaseModelBackend
    .missing_packages`, l'inventaire `backend_inventory._packages_present`, son porteur
    `_DeclaredEngine`) — elle remplace la permissivité d'`ISOLATION` (« un backend déclaré ailleurs
    n'a rien à installer ici ») par une MESURE : un module présent dans un environnement est vu, où
    qu'il soit (Fabien, 2026-12-07 : l'environnement d'un modèle se dérive, il ne se déclare plus).
    Hors de Django (le service de voix importe ses backends sans réglages), seul ce processus se lit,
    comme avant.

    `environments` et `presence` (2026-12-16) : pour l'appelant qui pose la question EN SÉRIE — un
    inventaire des backends la posait 71 fois, et relisait autant de fois la déclaration des
    environnements et les dossiers d'import : 2 669 `stat` sur `/mnt/d`, 4,3 s de la page des backends
    et de celle des registres. `environments` : ses `executing_environments()`, lus UNE fois ;
    `presence` : un dict `{(module, environnement): présent}` qu'il garde le temps de SA série. Rien
    n'est gardé d'un appel à l'autre ici : une réponse ne peut pas devenir périmée."""
    import importlib.util
    modules = [m for m in (modules or ()) if m]
    if environments is None:
        try:
            from wama.common.utils.service_supervision import executing_environments
            environments = executing_environments()
        except Exception:  # noqa: BLE001 — sans réglages : ce processus seul, la lecture d'avant
            missing = []
            for module in modules:
                try:
                    if importlib.util.find_spec(module.split('.')[0]) is None:
                        missing.append(module)
                except (ImportError, ValueError):
                    missing.append(module)
            return missing

    def has(module, environment):
        if presence is None:
            return environment_has_module(module, environment)
        key = (module.split('.')[0], environment)
        if key not in presence:
            presence[key] = environment_has_module(module, environment)
        return presence[key]

    missing = [m for m in modules if not has(m, environments[0])]
    if not missing:
        return []
    for environment in environments[1:]:
        if all(has(m, environment) for m in modules):
            return []
    return missing


#: Ce qu'exporte un module dans un AUTRE environnement : son Python l'importe et rend `dir()`.
EXPORTS_PROBE = """
import importlib, json, sys
try:
    names = sorted(dir(importlib.import_module(sys.argv[1])))
except Exception as exc:
    names = {'error': (type(exc).__name__ + ': ' + str(exc))[:300]}
print(json.dumps(names))
"""

#: `{(environnement, module): (empreinte, noms)}` — la mémoire du processus ; le cache partagé
#: (`EXPORTS_CACHE_KEY`) évite qu'un autre processus relance la même sonde.
_EXPORTS: dict = {}
EXPORTS_CACHE_KEY = 'wama:environment-exports:{environment}:{module}:{stamp}'
EXPORTS_CACHE_S = 7 * 24 * 3600


def environment_exports(module: str, environment: str = '') -> frozenset:
    """Les noms qu'exporte `module` dans `environment` (référence par défaut) — le `dir()` du module
    importé : la lecture paresseuse de la preuve d'un moteur (un `_LazyModule` de transformers
    n'importe aucun sous-module pour la rendre). Dans CE processus quand il tourne dans cet
    environnement ; sinon par le Python de l'environnement (`run_in_environment`) — jamais en
    important ici une autre version de la librairie. Gardé tant que les dossiers d'installation de
    l'environnement n'ont pas bougé (l'empreinte d'`installed_distributions`), en mémoire et au cache
    partagé : une sonde par environnement et par installation, pas par question. Vide : module
    absent, ou la sonde a échoué (dit au journal)."""
    import hashlib
    import importlib
    import json
    paths = environment_paths(environment)
    sites = (sys.path if paths is None else paths)
    stamp = tuple((p, file_stamp(p)) for p in sites
                  if p and p.rstrip('\\/').endswith(('site-packages', 'dist-packages')))
    memo = _EXPORTS.get((environment or '', module))
    if memo is not None and memo[0] == stamp:
        return memo[1]
    if paths is None:
        try:
            names = frozenset(dir(importlib.import_module(module)))
        except Exception:  # noqa: BLE001 — absent ou cassé ici : il n'exporte rien
            names = frozenset()
        _EXPORTS[(environment or '', module)] = (stamp, names)
        return names
    if not paths:
        return frozenset()                     # environnement pas construit : rien d'installé
    from wama.common.utils.service_supervision import reference_environment, run_in_environment
    name = environment or reference_environment()
    key = EXPORTS_CACHE_KEY.format(environment=name, module=module,
                                   stamp=hashlib.sha1(repr(stamp).encode()).hexdigest()[:16])
    try:
        from django.core.cache import cache
        shared = cache.get(key)
    except Exception:  # noqa: BLE001 — cache injoignable : la sonde répond
        cache, shared = None, None
    if shared is None:
        try:
            proc = run_in_environment(name, EXPORTS_PROBE, [module], timeout=600)
            said = json.loads(((proc.stdout or '').strip().splitlines() or ['null'])[-1])
        except Exception as exc:  # noqa: BLE001 — la sonde n'a pas pu répondre : rien n'est prouvé
            logger.warning('[environnements] ce qu’exporte %s dans « %s » : sonde impossible (%s)',
                           module, name, exc)
            return frozenset()
        if isinstance(said, dict) or said is None:
            logger.info('[environnements] %s ne s’importe pas dans « %s » : %s', module, name,
                        (said or {}).get('error') if isinstance(said, dict) else 'aucune réponse')
            said = []
        shared = said
        if cache is not None:
            cache.set(key, shared, EXPORTS_CACHE_S)
    names = frozenset(shared)
    _EXPORTS[(environment or '', module)] = (stamp, names)
    return names


def class_environments(module: str, names, environments=None) -> list:
    """Les environnements d'exécution (`executing_environments`, dans leur ordre) où `module` exporte
    AU MOINS UNE des classes `names` — la preuve qu'un moteur exécute ce qu'un snapshot nomme
    (`model_registry.snapshot_classes`), posée dans CHAQUE environnement, plus seulement dans celui
    du processus. Hors de Django, ce processus seul répond (`['']` s'il l'exporte)."""
    wanted = {str(n) for n in (names or ()) if n}
    if not wanted:
        return []
    if environments is None:
        try:
            from wama.common.utils.service_supervision import executing_environments
            environments = executing_environments()
        except Exception:  # noqa: BLE001 — sans réglages : ce processus seul
            import importlib
            try:
                return [''] if wanted & set(dir(importlib.import_module(module))) else []
            except Exception:  # noqa: BLE001
                return []
    return [environment for environment in environments
            if wanted & environment_exports(module, environment)]


#: `{environnement: (empreinte, relevé)}` — la mémoire du processus ; le cache partagé
#: (`INSTALLED_CACHE_KEY`) évite que chaque processus relise les métadonnées de l'environnement.
_INSTALLED: dict = {}
INSTALLED_CACHE_KEY = 'wama:installed-distributions:{environment}:{stamp}'
INSTALLED_CACHE_S = 7 * 24 * 3600


def installed_distributions(environment: str = '') -> dict:
    """`{clé normalisée: {name, version, license, requires, origin}}` des distributions INSTALLÉES
    dans `environment` (celui de référence par défaut) — la licence telle que la lit le manifeste
    `library` (`licence_courte`), les dépendances par leur nom normalisé, l'ORIGINE hors index
    (`distribution_origin`, '' pour un index). Gardé tant que les dossiers d'installation n'ont pas
    bougé (la même empreinte que `_distributions`), en mémoire ET au cache partagé, comme
    `environment_exports` : la relecture coûte de 18 à 29 s par environnement sur `/mnt/d` (mesuré
    le 2026-12-12), et chaque worker gunicorn la payait au premier affichage de la page des
    librairies — 75 s pour trois environnements."""
    import hashlib
    from wama.common.manifests.builtin.library import dependency_names, licence_courte
    paths = environment_paths(environment)
    stamp = tuple((p, file_stamp(p)) for p in (sys.path if paths is None else paths)
                  if p and p.rstrip('\\/').endswith(('site-packages', 'dist-packages')))
    cached = _INSTALLED.get(environment or '')
    if cached is not None and cached[0] == stamp:
        return cached[1]
    key = INSTALLED_CACHE_KEY.format(environment=environment or '-',
                                     stamp=hashlib.sha1(repr(stamp).encode()).hexdigest()[:16])
    try:
        from django.core.cache import cache
        found = cache.get(key)
    except Exception:  # noqa: BLE001 — cache injoignable (ou hors de Django) : on relit
        cache, found = None, None
    if found is None:
        found = {}
        for dist in environment_distributions(environment):
            meta = dist.metadata
            name = meta['Name'] if meta else None
            if not name:
                continue
            found[_normalise(name)] = {
                'name': name, 'version': dist.version or '', 'license': licence_courte(meta) or '',
                # La règle des dépendances d'une distribution est celle du manifeste `library`.
                'requires': sorted({_normalise(n) for n in dependency_names(dist.requires)}),
                'origin': distribution_origin(dist),
            }
        if cache is not None:
            try:
                cache.set(key, found, INSTALLED_CACHE_S)
            except Exception:  # noqa: BLE001 — un cache qui refuse n'empêche pas de répondre
                logger.debug('[librairies] relevé de « %s » non partagé', environment, exc_info=True)
    _INSTALLED[environment or ''] = (stamp, found)
    return found


#: Lectures au plus d'une fiche PyPI : le proxy la COUPE parfois en cours de route (mesuré le
#: 2026-11-06, 38 Ko lus sur 46, puis la fiche entière à l'appel suivant).
PYPI_READS = 3


def published_release(dist: str, fetcher=None, version: str = '') -> dict | None:
    """Ce que PyPI PUBLIE d'une distribution, à sa dernière version — ou à `version` (2026-12-24 : ce
    qu'une librairie apporte se déclare à la version que pip a résolue pour elle,
    `settle_brought_first`) — (source déclarée `pypi`) :
    `{name, version, requires_python, dependencies, info}` — `dependencies` selon la règle du
    manifeste `library` (`dependency_names`), `info` la fiche brute ; None si PyPI ne répond pas.

    Sorti du rôle `librarian` (`role_utils.pypi_metadata`, 2026-11-06) le 2026-12-08, quand la route
    a eu besoin de la même lecture pour proposer les mises à jour (`library_updates`, multi-venv
    étape 4) : une lecture, deux lecteurs. `fetcher(url) -> texte` remplace le client des sources
    déclarées (`SourceClient` : adresse et proxy lus au registre, appels comptés) — le rôle passe le
    sien, un test le sien."""
    import http.client
    import json

    if not dist:
        return None
    path = f'/pypi/{dist}/{version}/json' if version else f'/pypi/{dist}/json'
    data = None
    for _attempt in range(PYPI_READS):
        try:
            if fetcher is not None:
                from wama.common.external_sources import base_url
                data = json.loads(fetcher(f"{base_url('pypi')}{path}"))
            else:
                data = _pypi_client().get_json(path, {})
            break
        except http.client.IncompleteRead:
            continue
        except Exception as exc:  # noqa: BLE001 — une coupure de requests se réessaie aussi
            if type(exc).__name__ == 'ChunkedEncodingError':
                continue
            return None
    info = (data or {}).get('info') or {}
    if not info.get('version'):
        return None
    from wama.common.manifests.builtin.library import dependency_names
    return {'name': info.get('name') or dist, 'version': info['version'],
            'requires_python': info.get('requires_python') or '',
            'dependencies': dependency_names(info.get('requires_dist')), 'info': info}


def _pypi_client():
    from wama.common.utils.source_client import SourceClient

    class PyPIClient(SourceClient):
        slug = 'pypi'
        timeout_s = 30.0
    return PyPIClient()


def unregistered(installed: dict, registry_keys) -> dict:
    """Les distributions installées que le registre ne porte pas (même forme qu'`installed`)."""
    registry = {_normalise(k) for k in registry_keys}
    return {name: dist for name, dist in installed.items() if name not in registry}


def pulled_by(installed: dict, registry_keys) -> dict:
    """`{distribution hors registre: [librairies du registre qui la tirent]}` — pour chaque
    librairie du registre, ce que ses dépendances installent sans passer par une AUTRE librairie
    du registre (celle-là en répond elle-même). Une distribution que rien du registre ne tire
    n'y figure pas : elle est installée hors de la route (outillage, reliquat)."""
    registry = {_normalise(k) for k in registry_keys}
    parents = {}
    for root in sorted(registry & set(installed)):
        seen, stack = set(), list(installed[root]['requires'])
        while stack:
            name = stack.pop()
            if name in seen or name in registry or name not in installed:
                continue
            seen.add(name)
            stack.extend(installed[name]['requires'])
        for name in seen:
            parents.setdefault(name, []).append(installed[root]['name'])
    return parents


# ── La COMPATIBILITÉ d'un état : ce que chaque distribution exige, et ce qui le rompt ─────────────
#
# Multi-venv, la pile d'un environnement (2026-12-07, demande de Fabien : « automatise la pile »).
# Un ÉTAT est `{clé normalisée: {name, version, requirements}}` — celui d'un environnement mesuré
# (`environment_state`), ou celui qu'une installation SIMULÉE laisserait (`simulated_state`, les
# métadonnées que pip a résolues sans rien écrire). La lecture de ce qui est rompu est la même pour
# les deux (`requirement_ruptures`) : c'est ce qui permet de dire qu'une installation rompt une
# exigence QUI NE L'ÉTAIT PAS — le venv principal en porte déjà des dizaines (des épingles d'amont,
# `INFRA §Venvs isolés`), seules les NOUVELLES comptent.

def environment_state(environment: str = '') -> dict:
    """L'ÉTAT mesuré de `environment` (référence par défaut) : chaque distribution installée, sa
    version et ses exigences telles qu'elle les déclare (`Requires-Dist`)."""
    state = {}
    for dist in environment_distributions(environment):
        name = (dist.metadata or {}).get('Name')
        if name:
            state[_normalise(name)] = {'name': name, 'version': dist.version or '',
                                       'requirements': list(dist.requires or ())}
    return state


def simulated_state(state: dict, resolved: dict) -> dict:
    """L'état que laisserait une installation : `state` (mesuré) où chaque distribution que pip a
    RÉSOLUE (`{clé: {name, version, requirements}}`, `model_installer.simuler_installation`)
    remplace celle qui était là. Une distribution résolue sans ses exigences (rapport absent) garde
    celles de la version installée — le seul cas où une exigence n'est pas lue."""
    merged = dict(state)
    for key, item in (resolved or {}).items():
        before = state.get(key) or {}
        requirements = item.get('requirements')
        merged[key] = {'name': item.get('name') or before.get('name') or key,
                       'version': item.get('version') or '',
                       'requirements': list(before.get('requirements') or ())
                       if requirements is None else list(requirements)}
    return merged


def requirement_ruptures(state: dict) -> list:
    """Les exigences ROMPUES d'un état : `[{distribution, version, requirement, requires, found}]`
    — `distribution` (clé normalisée) exige `requirement` (PEP 508), que la distribution `requires`
    ne satisfait pas (`found` : sa version, ou None quand elle manque). Une exigence d'extra, ou dont
    le marqueur ne vaut pas pour ce Python, n'est pas tirée : elle ne se rompt pas. Une version
    illisible ne se juge pas (rien n'est supposé)."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.version import InvalidVersion, Version

    ruptures = []
    for key, item in sorted(state.items()):
        for line in item.get('requirements') or ():
            try:
                req = Requirement(line)
            except InvalidRequirement:
                continue
            if req.marker and not req.marker.evaluate({'extra': ''}):
                continue
            needed = _normalise(req.name)
            found = (state.get(needed) or {}).get('version')
            if found:
                try:
                    if req.specifier.contains(Version(found), prereleases=True):
                        continue
                except InvalidVersion:
                    continue
            ruptures.append({'distribution': key, 'version': item.get('version') or '',
                             'requirement': str(req), 'requires': needed, 'found': found})
    return ruptures


def rupture_key(rupture: dict) -> tuple:
    """Ce qui fait l'IDENTITÉ d'une rupture d'un état à l'autre : qui exige, et quoi — pas les
    versions, qui changent justement entre l'état mesuré et l'état simulé."""
    return rupture['distribution'], rupture['requires']


def accepted_unmet() -> set:
    """Les exigences PROPRES d'une librairie qu'un administrateur a accepté de ne pas tenir —
    `{(distribution, distribution exigée)}`, clés normalisées, lues au registre
    (`constraints.unmet_requirements`, validé avec le manifeste ; 2026-12-15, décision de Fabien).

    Une épingle d'amont que la pile de WAMA dépasse (`numpy<2` de clearvoice, mesuré sans effet sur
    numpy 2.3.5) n'est pas une rupture À REFUSER une fois acceptée : le venv principal en portait
    déjà des dizaines, posées avant la garde des ruptures. L'acceptation ne vaut que pour ce que la
    librairie exige ELLE-MÊME, nommément ; ce que les autres distributions exigent d'elle reste gardé."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library

    pairs = set()
    for lib in Library.objects.filter(constraints__has_key='unmet_requirements'):
        own = spec_distribution(lib.pip_spec) if lib.pip_spec else _normalise(lib.key)
        for name in (lib.constraints or {}).get('unmet_requirements') or ():
            if isinstance(name, str) and name.strip():
                pairs.add((own, _normalise(name)))
    return pairs


def new_ruptures(measured: dict, resolved: dict, accepted=None) -> list:
    """Les exigences que l'état laissé par une installation simulée (`resolved`, ce que pip a résolu)
    ROMPRAIT et que l'état `measured` ne rompait pas déjà — dans les DEUX sens : ce que la version
    installée exige (sous `--no-deps`, pip ne le résout pas) et ce que les distributions déjà là
    exigent d'elle (pip ne relit jamais les exigences de ce qu'il ne touche pas). Une exigence propre
    qu'un administrateur a acceptée (`accepted`, le registre par défaut : `accepted_unmet`) n'en est
    pas une — le rôle qui les MESURE pour les nommer passe un ensemble vide."""
    known = {rupture_key(r) for r in requirement_ruptures(measured)}
    known |= accepted_unmet() if accepted is None else set(accepted)
    return [r for r in requirement_ruptures(simulated_state(measured, resolved))
            if rupture_key(r) not in known]


def said_ruptures(ruptures) -> str:
    """Les ruptures (`new_ruptures`) dites en une phrase — la même pour l'installation qui les refuse
    et la mise à jour qui ne s'applique pas."""
    return ' ; '.join(f"{r['distribution']} {r['version']} exige {r['requirement']} (trouvé : "
                      f"{r['found'] or 'absent'})" for r in ruptures)


def requirement_closure(state: dict, roots) -> set:
    """Les distributions (clés normalisées) que `roots` tirent dans `state`, elles comprises — par
    leurs exigences tirées (extras et marqueurs écartés, comme `requirement_ruptures`)."""
    from packaging.requirements import InvalidRequirement, Requirement

    seen, stack = set(), [_normalise(r) for r in roots]
    while stack:
        key = stack.pop()
        if key in seen or key not in state:
            continue
        seen.add(key)
        for line in state[key].get('requirements') or ():
            try:
                req = Requirement(line)
            except InvalidRequirement:
                continue
            if req.marker and not req.marker.evaluate({'extra': ''}):
                continue
            stack.append(_normalise(req.name))
    return seen
