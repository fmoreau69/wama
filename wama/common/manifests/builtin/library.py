"""
Kind `library` — brique logicielle externe (dépôt, licence, install), SPEC §7.1/§7.4-3.

Frontière (§7.1) : le manifeste `library` possède le dépôt, la licence, la version,
l'install, les points d'entrée et les contraintes techniques — JAMAIS l'usage qu'une
app en fait (ça, c'est le `requires` de l'app).

Extraction MÉCANIQUE depuis les métadonnées du paquet INSTALLÉ (`importlib.metadata`) :
ce qui n'est pas extractible (contraintes GPU/OS, capacités techniques fines) reste
absent plutôt qu'inventé — c'est le rôle wama-dev-ai « projet GitHub → manifeste
library » (§7.4-4) de les remplir, ce corpus servant d'exemples.

`key` = nom de distribution (PyPI), p.ex. 'faster-whisper'.

Une librairie VENDORISÉE qui importe le code d'une AUTRE librairie que pip ne sait pas installer
la déclare dans son `requires` d'enveloppe (2026-11-13) — `body.dependencies` reste la liste des
noms PyPI, dans le venv ; `requires` désigne un manifeste qui doit exister et s'installer d'abord.
"""

from __future__ import annotations

import functools
import hashlib
import re
from typing import Optional

from ..kinds import ManifestKind, register_kind


def validate_library_body(body: dict) -> list[str]:
    errs: list[str] = []
    if not isinstance(body, dict):
        return ["body 'library' doit être un dict"]

    ident = body.get('identity') or {}
    if not isinstance(ident, dict):
        errs.append("identity doit être un dict")
    elif not ident.get('version'):
        errs.append("identity.version manquant (une library sans version n'est pas installable)")
    elif ident.get('license') and (len(str(ident['license'])) > LICENCE_MAX
                                   or '\n' in str(ident['license'])):
        # Un manifeste porte un IDENTIFIANT de licence, jamais son texte : le registre le
        # projette dans 128 caractères, et un texte y faisait échouer la projection (07/09).
        errs.append(f"identity.license est un TEXTE ({len(str(ident['license']))} car.), "
                    f"pas un identifiant (≤ {LICENCE_MAX}, sans retour à la ligne)")
    elif ident.get('author') and len(str(ident['author'])) > AUTHOR_MAX:
        # Même raison que la licence (2026-11-06) : le registre projette l'auteur dans 200
        # caractères, et la liste d'adresses de `pydantic` (513) y faisait échouer la projection.
        errs.append(f"identity.author dépasse le registre ({len(str(ident['author']))} car., "
                    f"≤ {AUTHOR_MAX}) — l'extraction le borne (`author_name`)")

    role = ident.get('role') if isinstance(ident, dict) else None
    if role and role not in LIBRARY_ROLES:
        errs.append(f"identity.role inconnu ({role!r}) — attendu : {', '.join(LIBRARY_ROLES)}")

    install = body.get('install') or {}
    if not isinstance(install, dict):
        errs.append("install doit être un dict")
    elif install.get('pip') and install.get('vendor'):
        errs.append("install.pip ET install.vendor : une librairie s'installe par pip OU se "
                    "vendorise, jamais les deux")
    elif install.get('vendor'):
        err = vendor_spec_error(install['vendor'])
        if err:
            errs.append(f"install.vendor : {err}")
    elif not install.get('pip'):
        errs.append("install.pip manquant (spécificateur d'installation) — ou install.vendor "
                    "pour une librairie que pip ne sait pas installer")
    if isinstance(install, dict) and install.get('environments') is not None:
        errs.extend(environments_errors(install))
    if isinstance(install, dict) and install.get('origin') is not None:
        # L'ORIGINE FIGÉE d'une librairie pip hors de PyPI par nom (2026-12-08, voie (a) acceptée
        # par Fabien) : un dépôt GitHub à un commit, une roue d'une version GitHub à son empreinte,
        # un index d'une source déclarée — le même verrou que l'installation.
        from wama.model_manager.services.model_installer import library_origin_error
        if not install.get('pip'):
            errs.append("install.origin : une origine se déclare avec install.pip (« nom==version »)")
        elif library_origin_error(install['origin']):
            errs.append(f"install.origin : {library_origin_error(install['origin'])}")

    for cle in ('entry_points', 'constraints'):
        v = body.get(cle)
        if v is not None and not isinstance(v, dict):
            errs.append(f"{cle} doit être un dict")
    # `constraints.pip` (2026-09-15) : versions du venv que l'installation ne doit pas déplacer,
    # passées à pip par `-c`. Le verrou « nom==version » s'applique à l'installation
    # (`model_installer.pip_constraint_errors`) ; ici on ne garde que la FORME.
    pins = (body.get('constraints') or {}).get('pip') if isinstance(body.get('constraints'), dict) else None
    if pins is not None and (not isinstance(pins, list)
                             or not all(isinstance(p, str) for p in pins)):
        errs.append("constraints.pip doit être une liste de spécificateurs « nom==version »")
    # `constraints.no_deps` (2026-10-01) : installer SANS les dépendances — le pendant du
    # `PIP_NO_DEPS` des backends, pour une librairie dont la résolution déplacerait le venv
    # (accelerate 1.12 : pip rétrogradait nvidia-nccl-cu12 pour satisfaire le pin de torch).
    no_deps = (body.get('constraints') or {}).get('no_deps') if isinstance(body.get('constraints'), dict) else None
    if no_deps is not None and not isinstance(no_deps, bool):
        errs.append("constraints.no_deps doit être un booléen")
    # `constraints.build_isolation` (2026-12-09) : faux = construire la source contre les paquets de
    # l'environnement (`--no-build-isolation`, `model_installer.build_options`) — une source qui importe
    # numpy à sa construction sans le déclarer (xtcocotools).
    isolation = (body.get('constraints') or {}).get('build_isolation') if isinstance(body.get('constraints'), dict) else None
    if isolation is not None and not isinstance(isolation, bool):
        errs.append("constraints.build_isolation doit être un booléen")
    # `constraints.unmet_requirements` (2026-12-15) : les distributions dont la librairie exige une
    # version que l'environnement ne tient pas, ACCEPTÉ en validant le manifeste
    # (`library_index.accepted_unmet`). Sans `no_deps`, pip les résoudrait : il n'y a rien à accepter.
    unmet = (body.get('constraints') or {}).get('unmet_requirements') if isinstance(body.get('constraints'), dict) else None
    if unmet is not None:
        if not isinstance(unmet, list) or not all(isinstance(n, str) and n.strip() for n in unmet):
            errs.append("constraints.unmet_requirements doit être une liste de noms de distribution")
        elif unmet and no_deps is not True:
            errs.append("constraints.unmet_requirements ne vaut qu'avec constraints.no_deps")
    deps = body.get('dependencies')
    if deps is not None and not isinstance(deps, list):
        errs.append("dependencies doit être une liste")
    return errs


def environments_errors(install: dict) -> list:
    """`install.environments` (multi-venv, décision de Fabien du 2026-12-06) : `{environnement:
    spécificateur}`, les venvs où la librairie DOIT être installée — par défaut le seul
    environnement de référence, à `install.pip`. Un environnement à part sert une librairie que le
    principal ne peut pas accueillir sans déplacer ses paquets (`model_installer.environment_answer`).
    Ici la FORME seulement : des noms d'environnement, et la MÊME distribution qu'`install.pip` (le
    verrou du pin exact s'applique à l'installation, `pip_spec_error`). Une librairie vendorisée
    n'en a pas : son clone vit hors des venvs."""
    from wama.common.utils.service_supervision import ENVIRONMENT_NAME
    environments = install.get('environments')
    if not isinstance(environments, dict) or not environments:
        return ["install.environments doit être un dict non vide {environnement: spécificateur}"]
    if install.get('vendor'):
        return ["install.environments : une librairie vendorisée vit hors des venvs"]
    errs = []
    own = spec_distribution(install.get('pip') or '')
    for name, spec in environments.items():
        if not isinstance(name, str) or not ENVIRONMENT_NAME.fullmatch(name):
            errs.append(f"install.environments : nom d'environnement invalide {name!r} "
                        "(minuscules, chiffres, « _ »)")
        elif not isinstance(spec, str) or not spec.strip():
            errs.append(f"install.environments.{name} : spécificateur manquant")
        elif own and spec_distribution(spec) != own:
            errs.append(f"install.environments.{name} : {spec!r} n'est pas la distribution "
                        f"d'install.pip ({own})")
    return errs


def spec_distribution(spec: str) -> str:
    """Le nom NORMALISÉ de la distribution d'un spécificateur pip (`Foo_Bar[x]==1` → `foo-bar`) —
    la seule lecture, pour le manifeste comme pour la route d'installation (`model_installer`)."""
    from packaging.utils import canonicalize_name
    match = re.match(r'\s*([A-Za-z0-9._-]+)', spec or '')
    return canonicalize_name(match.group(1)) if match else ''


#: RÔLE d'une librairie (`identity.role`) — une étiquette de LECTURE, pour filtrer, trier et
#: retrouver ; jamais une condition d'entrée au registre (le critère reste « le code de WAMA
#: l'importe », `library_index.unseeded`). DÉCLARÉ au manifeste : il dit ce qu'est la librairie
#: pour WAMA et ne se mesure pas juste (un moteur isolé ou vendorisé ne se voit pas d'ici, essai du
#: 2026-11-15). Six rôles (Fabien, 2026-11-17 ; noms éprouvés par le concile) — le rôle suit
#: l'USAGE PRINCIPAL dans WAMA, pas ce que l'auteur du paquet en dit :
#:   • `platform`   — le socle : ce sans quoi WAMA ne démarre pas ou ne sert pas, le cadre de ses
#:                    services locaux compris ; nécessaire à l'EXÉCUTION. Il est la strate 1
#:                    (`library_index.platform_libraries`) : jamais cité dans un `requires` ;
#:   • `engine`     — ce qui fait tourner les moteurs des modèles, et leurs dépendances ;
#:   • `processing` — ce qui lit, transforme ou produit les contenus : médias, documents, données ;
#:   • `external`   — ce qui relie WAMA au dehors (le registre `external_sources` : fournisseurs
#:                    LLM, Hub, import depuis le web, canaux, MCP, services en ligne) ;
#:   • `tooling`    — ce qui sert à vérifier ou maintenir WAMA, pas à le faire tourner ;
#:   • `app`        — ce qui ne sert qu'à une app : son MONDE (enveloppe `world`, MESURÉ à
#:                    l'extraction) dit laquelle — une librairie de plusieurs mondes n'est pas `app`.
#: (« process » et « connector » sont pris : nœud d'un pipeline, carte du monde Data.)
LIBRARY_ROLES = {'platform': 'Socle', 'engine': 'Moteur', 'processing': 'Traitement',
                 'external': 'Sources externes', 'tooling': 'Outillage', 'app': 'App'}


#: Longueur du champ `Library.license` (un IDENTIFIANT — 'MIT', 'Apache-2.0' — jamais un texte).
LICENCE_MAX = 128

#: Longueur du champ `Library.author`.
AUTHOR_MAX = 200


# ── Route VENDOR (ROADMAP D-a, décision de Fabien le 2026-09-30) ─────────────────────────
# La norme reste pip. Mais certaines librairies ne sont PAS des paquets (MuseTalk, CodeFormer,
# TripoSR : dépôts sans `setup.py`, lancés par chemin en sous-processus) : pip n'a rien à
# installer, et elles vivaient dans des scripts shell qui clonaient `main` sans épingle (`git
# pull`) et réappliquaient leurs correctifs à la main — ou jamais (le correctif MuseTalk du
# 07/09 n'était réappliqué par rien). Une librairie vendorisée se déclare donc comme les autres,
# avec les MÊMES verrous transposés : pas d'URL libre (le dépôt se dit « owner/name », l'adresse
# se dérive de la source déclarée `github`), un COMMIT exact (jamais une branche ni un tag, qui
# bougent), un correctif versionné dans `patches/`, et la même allowlist humaine.
_VENDOR_REPO_RE = re.compile(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$')
_VENDOR_COMMIT_RE = re.compile(r'^[0-9a-f]{40}$')
_VENDOR_ENGINE_RE = re.compile(r'^[a-z][a-z0-9_]*$')
_VENDOR_PATCH_RE = re.compile(r'^patches/[A-Za-z0-9._-]+\.(diff|patch)$')
_VENDOR_IGNORE_RE = re.compile(r'^[A-Za-z0-9_.-]+(/[A-Za-z0-9_.-]+)*/?$')
#: `import_root` (2026-11-13) : le dossier du clone d'où ses paquets s'IMPORTENT (`src` pour un dépôt
#: en disposition src/), vide = la racine. Lu quand une AUTRE librairie vendorisée la requiert
#: (`required_vendor_roots`) : son code fait `import dacvae`, le clone doit être sur le chemin.
VENDOR_FIELDS = ('repo', 'commit', 'engine', 'patch', 'ignore', 'import_root')
#: SECONDE FORME (2026-12-26, demande de Fabien : la route des extensions Blender) — un PROGRAMME que son
#: éditeur publie en archive (Blender) : ni un paquet, ni un dépôt à lire. `archive` dit d'où, dans le
#: vocabulaire des origines figées (`model_installer.declared_origin_error` : source déclarée, chemin,
#: empreinte), et `executable` le fichier à lancer, relatif à l'archive dépliée. Pas de correctif ni de
#: chemins ignorés : on ne modifie pas un programme publié.
#: Un programme que son éditeur publie en PLUSIEURS archives les déclare aussi (`additions`, dépliées dans
#: le même dossier) ; un programme qui sert à CONSTRUIRE des librairies dit les variables que leur
#: construction lit (`build_env` : nom → chemin dans le dossier, '' = le dossier lui-même) — le
#: compilateur CUDA, 2026-12-30 (`model_installer.library_build_env`).
ARCHIVE_FIELDS = ('archive', 'engine', 'executable', 'additions', 'build_env')
_BUILD_VARIABLE_RE = re.compile(r'^[A-Z][A-Z0-9_]*$')
ARCHIVE_SUFFIXES = ('.tar.xz', '.tar.gz', '.tar.bz2')
#: Ce que l'installation écrit dans le dossier d'une archive dépliée : son empreinte et la taille de ses
#: fichiers — le pendant du `.git` d'un clone.
ARCHIVE_MARKER = '.wama-archive.json'


_ENGINE_REFUSAL = ("engine manquant ou invalide — c'est le nom du dossier sous "
                   "`settings.BACKEND_VENDOR_DIR`, égal au `ENGINE` du backend qui l'exécute")


def _vendor_archive_error(vendor: dict) -> Optional[str]:
    """Motif de refus de la forme ARCHIVE d'`install.vendor`, ou None — pure, comme l'autre."""
    from wama.model_manager.services.model_installer import _SHA256_RE, declared_origin_error
    unknown = sorted(set(vendor) - set(ARCHIVE_FIELDS))
    if unknown:
        return f"champ(s) sans objet pour une archive : {', '.join(unknown)}"
    additions = vendor.get('additions') or []
    if not isinstance(additions, list):
        return "additions doit être une liste d'archives"
    for archive in vendor_archives(vendor):
        error = declared_origin_error(archive)
        if error:
            return f"archive : {error}"
        if not str(archive.get('file') or '').endswith(ARCHIVE_SUFFIXES):
            return f"archive refusée : {archive.get('file')!r} — {', '.join(ARCHIVE_SUFFIXES)}"
        if not _SHA256_RE.match(str(archive.get('sha256') or '')):
            return "archive : sha256 manquant ou invalide — l'empreinte publiée (64 hexadécimaux)"
    if not _VENDOR_ENGINE_RE.match(str(vendor.get('engine') or '')):
        return _ENGINE_REFUSAL
    executable = str(vendor.get('executable') or '')
    if not _VENDOR_IGNORE_RE.match(executable) or executable.endswith('/') or '..' in executable:
        return f"executable refusé : {executable!r} — le programme, relatif à l'archive dépliée"
    build_env = vendor.get('build_env')
    if build_env is not None and not isinstance(build_env, dict):
        return "build_env doit être un dict {VARIABLE: chemin dans le dossier du programme}"
    for name, path in (build_env or {}).items():
        if not _BUILD_VARIABLE_RE.match(str(name)) or name in ('PATH', 'LD_PRELOAD', 'LD_LIBRARY_PATH'):
            return f"build_env refusé : {name!r} — une variable propre à l'outil, en majuscules"
        if path and (not _VENDOR_IGNORE_RE.match(str(path)) or '..' in str(path)):
            return f"build_env.{name} refusé : {path!r} — un chemin dans le dossier du programme"
    return None


def vendor_archives(vendor: dict) -> list:
    """Les archives d'un programme, dans l'ordre où elles se déplient : la sienne, puis ses `additions`."""
    return [a if isinstance(a, dict) else {} for a in [vendor.get('archive'), *(vendor.get('additions') or [])]]


def vendor_pin(vendor: dict) -> str:
    """Ce qui FIGE une librairie vendorisée : le commit de son dépôt, ou l'empreinte de son archive —
    celle de toutes ses archives quand elle en a plusieurs."""
    if vendor.get('additions'):
        joined = ' '.join(str(a.get('sha256') or '').lower() for a in vendor_archives(vendor))
        return hashlib.sha256(joined.encode()).hexdigest()
    return str(vendor.get('commit') or (vendor.get('archive') or {}).get('sha256') or '')


def vendor_ref(vendor: dict, digits: int = 40) -> str:
    """D'où vient une librairie vendorisée, en une chaîne (`source.ref` de son manifeste) ; `digits` :
    chiffres du commit gardés (la page en montre douze)."""
    archive = vendor.get('archive')
    if archive:
        return f"{archive.get('source')}:{archive.get('file')}"
    return f"github:{vendor.get('repo')}@{str(vendor.get('commit') or '')[:digits]}"


def vendor_spec_error(vendor) -> Optional[str]:
    """Motif de refus d'une déclaration `install.vendor`, ou None — pendant de `pip_spec_error`.

    Pure (aucune I/O) : la validation d'un manifeste et l'installeur appliquent le même verrou.
    """
    if not isinstance(vendor, dict):
        return ("doit être un dict {repo, commit, engine, patch?, ignore?} ou "
                "{archive, engine, executable}")
    if 'archive' in vendor:
        return _vendor_archive_error(vendor)
    unknown = sorted(set(vendor) - set(VENDOR_FIELDS))
    if unknown:
        return f"champ(s) inconnu(s) : {', '.join(unknown)}"
    repo, commit = str(vendor.get('repo') or ''), str(vendor.get('commit') or '')
    if not _VENDOR_REPO_RE.match(repo) or '..' in repo:
        return (f"repo refusé : {repo!r} — forme exigée « owner/name » (GitHub, sans URL : "
                "l'adresse se dérive de la source déclarée `github`)")
    if not _VENDOR_COMMIT_RE.match(commit):
        return (f"commit refusé : {commit!r} — un SHA complet de 40 caractères hexadécimaux "
                "(jamais une branche ni un tag, qui bougent)")
    if not _VENDOR_ENGINE_RE.match(str(vendor.get('engine') or '')):
        return _ENGINE_REFUSAL
    patch = vendor.get('patch')
    if patch and (not _VENDOR_PATCH_RE.match(str(patch)) or '..' in str(patch)):
        return f"patch refusé : {patch!r} — un fichier .diff/.patch directement sous `patches/`"
    ignore = vendor.get('ignore')
    if ignore is not None:
        if not isinstance(ignore, list):
            return "ignore doit être une liste de chemins relatifs au clone"
        for p in ignore:
            if not isinstance(p, str) or not _VENDOR_IGNORE_RE.match(p) or '..' in p:
                return f"ignore refusé : {p!r} — chemin relatif au clone, sans « .. »"
    root = vendor.get('import_root')
    if root and (not isinstance(root, str) or not _VENDOR_IGNORE_RE.match(root) or '..' in root):
        return f"import_root refusé : {root!r} — chemin relatif au clone, sans « .. »"
    return None


# ── Librairies REQUISES par une librairie (2026-11-13, SAM Audio) ───────────────────────────
# Un moteur vendorisé peut importer le code d'AUTRES dépôts que pip ne sait pas installer (SAM
# Audio : `dacvae`, `perception_models`… tirés par `git+`). Chacun est sa propre librairie
# vendorisée (un dépôt, un commit) ; le lien se DÉCLARE par le `requires` de l'enveloppe — le
# champ commun à tous les kinds (`envelope.py`, `resolve_requires`), qu'aucune librairie ne lisait.
# L'installation pose les requises d'abord (`vendor_installer.install_vendor`) et l'import met
# leurs clones sur le chemin (`BaseModelBackend.import_vendored`).

def required_library_keys(key: str) -> list:
    """Les clés des librairies que le manifeste AUTORÉ de `key` requiert (`requires`, kind
    `library`), dans l'ordre déclaré ; [] sans manifeste ni `requires`."""
    manifest = authored_vendor_manifest(key) or {}
    return [ref['key'] for ref in manifest.get('requires') or []
            if isinstance(ref, dict) and ref.get('kind') == 'library' and ref.get('key')]


@functools.lru_cache(maxsize=1)
def _corpus_vendor_engines() -> dict:
    """`{moteur: clé}` des librairies vendorisées du corpus — lu UNE fois par processus (la
    disponibilité d'un backend se demande à chaque rendu de page) ; l'installation vendor l'oublie
    (`forget_vendor_engines`)."""
    from wama.common.manifests.corpus import corpus_manifests
    engines = {}
    for _path, manifest in corpus_manifests('library'):
        vendor = ((manifest.get('body') or {}).get('install') or {}).get('vendor') or {}
        if vendor.get('engine') and manifest.get('key'):
            engines.setdefault(vendor['engine'], manifest['key'])
    return engines


def forget_vendor_engines() -> None:
    """Oublie la lecture du corpus (après une installation ou une validation vendor)."""
    _corpus_vendor_engines.cache_clear()


def vendor_library_key(engine: str) -> str:
    """La clé de la librairie vendorisée dont le moteur est `engine` — '' sans elle. Lue au corpus
    (`install.vendor.engine`), puis au registre pour une librairie validée pas encore exportée."""
    key = _corpus_vendor_engines().get(engine)
    if key:
        return key
    from wama.common.models import Library
    return Library.objects.filter(vendor__engine=engine).values_list('key', flat=True).first() or ''


def vendored_declaration(engine: str) -> dict:
    """L'`install.vendor` déclaré du moteur `engine`, `{}` sans librairie qui le porte."""
    key = vendor_library_key(engine)
    manifest = (authored_vendor_manifest(key) if key else None) or {}
    return ((manifest.get('body') or {}).get('install') or {}).get('vendor') or {}


def vendored_import_root(engine: str):
    """Le dossier d'où le code du moteur s'importe : son clone, à son `import_root`."""
    from pathlib import Path

    from django.conf import settings
    root = Path(settings.BACKEND_VENDOR_DIR) / engine
    return root / (vendored_declaration(engine).get('import_root') or '')


def program_folder(engine: str):
    """Le dossier d'un programme posé d'une ARCHIVE (`settings.PROGRAMS_DIR`)."""
    from pathlib import Path

    from django.conf import settings
    return Path(settings.PROGRAMS_DIR) / engine


def vendored_executable(engine: str):
    """Le programme d'une librairie posée d'une ARCHIVE, ou None tant qu'il n'est pas installé."""
    name = vendored_declaration(engine).get('executable')
    path = program_folder(engine) / name if name else None
    return path if path and vendor_present(engine) and path.is_file() else None


def vendor_present(engine: str) -> bool:
    """Le moteur `engine` a-t-il été POSÉ par la route — un clone, ou une archive dépliée ?"""
    from pathlib import Path

    from django.conf import settings
    return ((Path(settings.BACKEND_VENDOR_DIR) / engine / '.git').exists()
            or (program_folder(engine) / ARCHIVE_MARKER).exists())


def required_vendor_roots(engine: str) -> list:
    """`[(moteur, chemin d'import)]` des librairies VENDORISÉES que le moteur `engine` requiert,
    transitivement, les plus profondes d'abord — chacune sous la racine déclarée
    (`BACKEND_VENDOR_DIR/<moteur>/<import_root>`). Une requise PyPI n'y figure pas : elle est dans
    le venv."""
    from pathlib import Path

    from django.conf import settings
    found, seen = [], {engine}

    def walk(key):
        for required in required_library_keys(key):
            manifest = authored_vendor_manifest(required) or {}
            vendor = ((manifest.get('body') or {}).get('install') or {}).get('vendor') or {}
            dep = vendor.get('engine') or ''
            if not dep or dep in seen:
                continue
            seen.add(dep)
            walk(required)
            root = Path(settings.BACKEND_VENDOR_DIR) / dep
            found.append((dep, root / vendor['import_root'] if vendor.get('import_root') else root))

    key = vendor_library_key(engine)
    if key:
        walk(key)
    return found


def import_vendored(engine: str, module: str, subdir: str = ''):
    """Importe un module du code VENDORISÉ `engine` (`BACKEND_VENDOR_DIR/<engine>/<subdir>`), les
    clones qu'il requiert sur le chemin après le sien (`required_vendor_roots`). Le geste de
    `BaseModelBackend.import_vendored`, sorti du backend le 2026-12-05 : le correcteur d'un banc
    (`benchpdf2md`, protocole `ocr` de `bench`) est du code vendorisé que nul moteur n'exécute."""
    import importlib
    import sys
    from pathlib import Path

    from django.conf import settings
    root = Path(settings.BACKEND_VENDOR_DIR) / engine
    root = root / subdir if subdir else root
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    for _engine, required in required_vendor_roots(engine):
        if str(required) not in sys.path:
            sys.path.append(str(required))
    return importlib.import_module(module)


def licence_courte(meta) -> Optional[str]:
    """Identifiant de licence depuis des métadonnées de distribution — ou None, jamais un TEXTE.

    ⚠ Défaut MESURÉ le 2026-09-07, au premier semis mécanique de 12 moteurs : `kokoro`,
    `python-doctr`, `sam3` et `suno-bark` mettent le texte INTÉGRAL de leur licence (1 à 11 Ko)
    dans le champ `License` des métadonnées, et l'extracteur le recopiait tel quel dans
    `identity.license` — que le registre projette dans un `CharField(128)`. La projection
    s'arrêtait en `DataError` au 6ᵉ manifeste. Trois d'entre eux portent pourtant un
    classifieur propre (« Apache Software License », « MIT License »).

    Ordre, du plus DÉCLARÉ au plus déduit :
      1. `License-Expression` (PEP 639) — l'identifiant SPDX, quand le paquet le fournit ;
      2. `License` s'il est COURT (≤ LICENCE_MAX) : c'est alors un identifiant, pas un texte ;
      3. le classifieur `License :: …`, débarrassé de ses préfixes — le libellé Trove tel quel
         (« MIT License »), sans table de traduction vers SPDX : on ne devine pas ;
      4. sinon None — une licence inconnue se dit, elle ne s'invente pas (`suno-bark` : texte
         seul, aucun classifieur ; `pyannote-audio`, `vibevoice`, `kokoro-onnx` : rien du tout,
         leur licence au registre est un enrichissement HUMAIN que l'extraction ne remplace pas).
    """
    expr = (meta.get('License-Expression') or '').strip()
    if expr:
        return expr[:LICENCE_MAX]
    brut = (meta.get('License') or '').strip()
    if brut and len(brut) <= LICENCE_MAX and '\n' not in brut:
        return brut
    for c in (meta.get_all('Classifier') or []):
        if c.startswith('License ::'):
            return c.split('::')[-1].strip()[:LICENCE_MAX]
    return None


def author_name(meta) -> Optional[str]:
    """L'auteur déclaré d'une distribution, borné au registre (`AUTHOR_MAX`) — ou None.

    ⚠ Défaut MESURÉ le 2026-11-06, au semis des librairies importées par le code WAMA : `pydantic`
    ne remplit que `Author-email`, une liste de douze « Nom <adresse> » (513 caractères), que la
    projection mettait dans un `CharField(200)` — `DataError`, comme la licence-texte du 07/09.

    `Author` d'abord, sinon `Author-email`, TELS QUE DÉCLARÉS quand ils tiennent dans le registre
    (les manifestes déjà semés ne bougent pas). Au-delà seulement : les NOMS sans leurs adresses
    (une attribution de licence cite un nom ; l'adresse quand aucun nom n'est donné), puis les
    premiers noms ENTIERS, la coupure marquée « … » — rien d'inventé, aucun nom coupé.
    """
    from email.utils import getaddresses

    declared = (meta.get('Author') or meta.get('Author-email') or '').strip()
    if not declared:
        return None
    if len(declared) <= AUTHOR_MAX:
        return declared
    names = [name.strip() or addr.strip() for name, addr in getaddresses([declared])]
    declared = ', '.join(n for n in names if n) or declared
    if len(declared) <= AUTHOR_MAX:
        return declared
    kept = ''
    for part in declared.split(', '):
        candidate = f'{kept}, {part}' if kept else part
        if len(candidate) + 2 > AUTHOR_MAX:
            break
        kept = candidate
    return f'{kept} …' if kept else declared[:AUTHOR_MAX - 2] + ' …'


def corpus_manifest(key: str) -> Optional[dict]:
    """Le manifeste `library` du corpus pour `key`, ou None (absent, illisible)."""
    import json

    from wama.common.manifests.corpus import corpus_folder
    path = corpus_folder('library') / f'{key}.json'
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def declared_role(key: str) -> str:
    """Le rôle DÉCLARÉ au manifeste du corpus (`identity.role`), ou '' — ce que l'extraction
    garde : les métadonnées d'un paquet ne disent pas à quoi il sert dans WAMA."""
    role = (((corpus_manifest(key) or {}).get('body') or {}).get('identity') or {}).get('role')
    return role if role in LIBRARY_ROLES else ''


def registry_role(key: str) -> str:
    """Le rôle que le REGISTRE tient d'un manifeste validé (`Library.role`, projeté de
    `identity.role`), ou '' — celui d'une librairie que le corpus ne connaît pas encore. Sa première
    extraction, au moment de « Valider », lit le paquet installé : sans ce repli, le rôle que la
    proposition déclarait n'atteignait jamais le corpus (2026-12-16, revérification : les
    dépendances de clearvoice y sont entrées sans rôle, le registre les portant). La même lecture
    que celle d'une librairie vendorisée pas encore au corpus (`_vendor_manifest_from_registry`).
    Jamais lu quand le corpus connaît la librairie : un rôle qu'on y retire ne revient pas du
    registre, qui le tient encore jusqu'à sa prochaine projection."""
    from wama.common.models import Library
    role = Library.objects.filter(key=key).values_list('role', flat=True).first()
    return role if role in LIBRARY_ROLES else ''


def authored_vendor_manifest(key: str) -> Optional[dict]:
    """Le manifeste AUTORÉ d'une librairie vendorisée, lu au corpus — ou None.

    Une librairie vendorisée n'est pas un paquet : `importlib.metadata` ne la connaît pas, donc
    rien à extraire. Comme un `dataset`, son manifeste EST l'origine. Sans ce retour,
    `manifest_export` la déclarait « extraction impossible » et ne la VALIDAIT jamais — le même
    angle mort que celui des manifestes autorés du 2026-09-07.

    Un manifeste PyPI déclaré AUTORÉ (`source.type`, 2026-10-16) fait foi de la même façon : il
    porte ce que les métadonnées du paquet ne disent pas — `constraints.no_deps` et la raison de
    l'écart (muscriptor, beat-this, rotary-embedding-torch). Ré-extrait du paquet installé, il
    perdait ces contraintes : la réinstallation suivante aurait tiré les dépendances que la
    contrainte écartait (starlette, épinglé pour le serveur MCP).
    """
    manifest = corpus_manifest(key)
    if manifest is None:
        return _vendor_manifest_from_registry(key)
    install = ((manifest.get('body') or {}).get('install') or {})
    authored = (manifest.get('source') or {}).get('type') == 'authored'
    return manifest if install.get('vendor') or authored else None


def _vendor_manifest_from_registry(key: str) -> Optional[dict]:
    """Le manifeste d'une librairie vendorisée PAS ENCORE au corpus, relu au registre `Library`.

    C'est l'inverse exact de `write_back_library` : le geste « Valider » d'une proposition
    projette au registre PUIS exporte au corpus (`proposals.apply` → `manifest_export`). Sans ce
    retour, l'export d'une première librairie vendorisée ne trouvait rien — ni corpus, ni paquet
    installé — et le geste annonçait un corpus écrit qui ne l'était pas (2026-10-01, YuE).
    """
    from wama.common.models import Library, Manifest
    lib = Library.objects.filter(key=key).exclude(vendor={}).first()
    if lib is None or not lib.vendor:
        return None
    # Le `requires` n'est pas une facette du registre (ce que la librairie EST) : il vient du
    # magasin, où la proposition validée l'a déposé (2026-11-13 — sinon l'export le perdait).
    stored = Manifest.objects.filter(manifest_kind='library', key=key).first()
    requires = list(getattr(stored, 'requires', None) or [])
    return {
        'manifest_kind': 'library', 'key': lib.key, 'schema_version': '1.0',
        'name': lib.name or lib.key, 'description': (lib.summary or '')[:500],
        'world': lib.world or 'transverse', 'visibility': 'public', 'projects': [],
        **({'requires': requires} if requires else {}),
        'source': {'type': 'authored',
                   'ref': vendor_ref(lib.vendor)},
        'body': {
            'identity': {'version': lib.version, 'license': lib.license or None,
                         'author': lib.author or None, 'summary': lib.summary or None,
                         'repository': lib.repository or None,
                         **({'role': lib.role} if lib.role else {})},
            # Vendorisée : jamais d'`environments` (son clone vit hors des venvs, `environments_errors`).
            'install': {'vendor': dict(lib.vendor)},
            'entry_points': lib.entry_points or {},
            'dependencies': list(lib.dependencies or []),
            'constraints': lib.constraints or {},
        },
    }


def extract_library(key: str) -> Optional[dict]:
    # Vendorisée ou AUTORÉE : le manifeste du corpus fait foi, AVANT toute recherche de
    # distribution — un paquet PyPI homonyme ne doit jamais se substituer au dépôt épinglé, ni ses
    # métadonnées effacer les contraintes déclarées.
    authored = authored_vendor_manifest(key)
    if authored is not None:
        # Le MONDE n'est pas un fait d'auteur, c'est une mesure : il se reprend pour une librairie
        # installée par pip (le code l'importe sous son nom de distribution). Une librairie
        # vendorisée n'est pas une distribution : rien à mesurer, sa déclaration reste.
        if ((authored.get('body') or {}).get('install') or {}).get('pip'):
            from wama.common.services.library_index import measured_world
            authored = {**authored, 'world': measured_world(key)}
        return authored

    # L'environnement de RÉFÉRENCE (multi-venv, 2026-12-06), jamais le venv du processus qui extrait :
    # lancée depuis venv_win, l'extraction déclarait de faux « périmés » (`PROJECT_STATUS`, 13/08).
    from wama.common.services.library_index import environment_distribution
    dist = environment_distribution(key)
    if dist is None:
        return None

    role = declared_role(dist.name) or declared_role(key)
    if not role and corpus_manifest(key) is None and corpus_manifest(dist.name) is None:
        role = registry_role(key)
    return _manifest_of_metadata(
        dist.metadata, dist.name, dist.version, dist.requires, role=role,
        console=sorted(ep.name for ep in dist.entry_points if ep.group == 'console_scripts'),
        ref=f'importlib.metadata:{dist.name}=={dist.version}')


def published_manifest(pin: str) -> Optional[dict]:
    """Le manifeste d'une distribution qui n'est installée NULLE PART, d'après ce que PyPI en publie à la
    version de `pin` (`library_index.published_release`) : les mêmes faits, extraits de la même façon
    que d'un paquet installé (`extract_library`). None si PyPI ne répond pas."""
    from email.message import Message

    from wama.common.services.library_index import published_release
    release = published_release(spec_distribution(pin), version=pin.partition('==')[2])
    if release is None:
        return None
    info, meta = release['info'], Message()
    for header, field in (('License-Expression', 'license_expression'), ('License', 'license'),
                          ('Author', 'author'), ('Author-email', 'author_email'), ('Summary', 'summary'),
                          ('Home-page', 'home_page'), ('Requires-Python', 'requires_python')):
        if info.get(field):
            meta[header] = str(info[field])
    for name, url in (info.get('project_urls') or {}).items():
        meta['Project-URL'] = f'{name}, {url}'
    for classifier in info.get('classifiers') or ():
        meta['Classifier'] = classifier
    return _manifest_of_metadata(meta, release['name'], release['version'], info.get('requires_dist'),
                                 ref=f"pypi:{release['name']}=={release['version']}")


def _manifest_of_metadata(meta, name: str, version: str, requires, *, ref: str, role: str = '',
                          console=()) -> dict:
    """Le manifeste que disent les métadonnées d'une distribution, installée ou publiée."""
    urls = {}
    for ligne in (meta.get_all('Project-URL') or []):
        nom, _, url = ligne.partition(',')
        urls[nom.strip().lower()] = url.strip()
    depot = (urls.get('source') or urls.get('repository') or urls.get('homepage')
             or meta.get('Home-page') or None)

    from wama.common.services.library_index import measured_world
    deps = dependency_names(requires)

    body = {
        'identity': {
            'version': version,
            'license': licence_courte(meta),
            # `Author` est souvent vide au profit de `Author-email` (« Nom <a@b.c> ») dans les
            # métadonnées PyPI modernes : on prend le premier des deux qui est renseigné plutôt
            # que de conclure « pas d'auteur » sur le seul champ historique — borné au registre,
            # les noms sans leurs adresses (`author_name`, 2026-11-06).
            'author': author_name(meta),
            'summary': meta.get('Summary') or None,
            'repository': depot,
            # DÉCLARÉ, pas extrait : repris du manifeste du corpus, et absent tant que personne
            # ne l'a posé (une clé vide périmerait tout le corpus pour rien).
            **({'role': role} if role else {}),
        },
        'install': {
            'pip': f"{name}=={version}",
            'requires_python': meta.get('Requires-Python') or None,
        },
        'entry_points': {'console_scripts': list(console)} if console else {},
        'dependencies': deps,
        # Non extractible mécaniquement (GPU/OS/points d'entrée sémantiques) : rempli par
        # le rôle wama-dev-ai (§7.4-4), jamais inventé ici.
        'constraints': {},
    }

    return {
        'manifest_kind': 'library',
        'key': name,
        'schema_version': '1.0',
        'name': name,
        'description': (meta.get('Summary') or '')[:500],
        # Le monde du code qui l'importe, MESURÉ (`library_index.measured_world`, 2026-11-17) :
        # `transverse` dès que le substrat ou plusieurs mondes s'en servent.
        'world': measured_world(name),
        'visibility': 'public',
        'projects': [],
        'source': {'type': 'extract', 'ref': ref},
        'body': body,
    }


# ── PROJECTION (write-back) ──────────────────────────────────────────────────────
# `library` est le kind PILOTE du manifeste-first (ROADMAP §16.7) : contrairement aux modèles
# (`AIModel` préexistait aux manifestes), il n'a AUCUN registre historique à réconcilier — son
# registre `common.models.Library` NAÎT de cette projection. Même contrat que `write_back_app` :
# `apply=False` = DRY-RUN qui retourne le plan ; `apply=True` écrit, idempotent et transactionnel.
#
# Ce que la projection n'écrit PAS, volontairement :
#   • `is_allowed` — l'allowlist est le verrou n°2 transposé d'Hermes. Si un manifeste ingéré
#     pouvait la positionner, il s'auto-autoriserait à installer et le verrou ne vaudrait rien.
#   • `is_installed` / `installed_version` — état runtime de CET hôte ; un manifeste est portable.

_CHAMPS_PROJETES = (
    ('name',            lambda m, b: m.get('name') or m.get('key') or ''),
    ('summary',         lambda m, b: (b.get('identity') or {}).get('summary') or m.get('description') or ''),
    ('version',         lambda m, b: (b.get('identity') or {}).get('version') or ''),
    ('license',         lambda m, b: (b.get('identity') or {}).get('license') or ''),
    ('author',          lambda m, b: (b.get('identity') or {}).get('author') or ''),
    ('repository',      lambda m, b: (b.get('identity') or {}).get('repository') or ''),
    ('role',            lambda m, b: (b.get('identity') or {}).get('role') or ''),
    ('world',           lambda m, b: m.get('world') or 'transverse'),
    ('pip_spec',        lambda m, b: (b.get('install') or {}).get('pip') or ''),
    ('requires_python', lambda m, b: (b.get('install') or {}).get('requires_python') or ''),
    ('entry_points',    lambda m, b: b.get('entry_points') or {}),
    ('dependencies',    lambda m, b: b.get('dependencies') or []),
    ('constraints',     lambda m, b: b.get('constraints') or {}),
    ('vendor',          lambda m, b: (b.get('install') or {}).get('vendor') or {}),
    # L'origine figée d'une librairie pip qui ne vient pas de PyPI par son nom (2026-12-08).
    ('origin',          lambda m, b: (b.get('install') or {}).get('origin') or {}),
    # Multi-venv (2026-12-06) : les environnements DÉCLARÉS — l'état mesuré, lui, ne se projette pas.
    ('environment_specs', lambda m, b: (b.get('install') or {}).get('environments') or {}),
)


def dependency_names(requirements) -> list:
    """Les dépendances d'une distribution — noms triés, depuis ses exigences PEP 508 (`Requires-Dist`
    du paquet installé, `requires_dist` de PyPI). Le nom est le préfixe du spécificateur ; une
    exigence d'EXTRA (`; extra == "gui"`) n'est pas une dépendance. Une règle pour les deux
    lectures (`extract_library`, et le rôle `librarian` sur un paquet publié, 2026-11-06)."""
    return sorted({m.group(0)
                   for d in (requirements or [])
                   if (';' not in d or 'extra' not in d.split(';', 1)[1])
                   for m in [re.match(r'[A-Za-z0-9._-]+', d.strip())] if m})


def write_settled_install(manifest: dict, settled: dict) -> dict:
    """Écrit au manifeste ce que la route a MESURÉ pour l'installer
    (`model_installer.settle_library_constraints`) — rendu par le rôle `librarian`, sans rien
    deviner :
      • des CONTRAINTES qui la font entrer dans l'environnement de référence → `constraints` ;
      • sinon, multi-venv (décision de Fabien du 2026-12-06), un ENVIRONNEMENT à part
        (`environment_answer`) → `install.environments`, seulement lui. « Valider » l'écrit au
        registre et déclare l'environnement s'il est neuf (`write_back_library`) ; installer la
        librairie le construit. Les AUTRES versions de la pile mesurée d'un environnement NEUF ne
        s'écrivent PAS ici (2026-12-07) : une contrainte vaut pour tous les environnements d'une
        librairie et ne demande rien — chacune est la déclaration de SA librairie
        (`companion_manifests`), proposée à côté ; ce que l'administrateur valide est ce qui sera
        construit, et la construction refuse ce que la pile écrirait sans déclaration.
    Un manifeste qui porte l'un ou l'autre devient autoré : ré-extrait du paquet installé, il les
    perdrait (`corpus_library_manifest`). Rend le manifeste, modifié en place."""
    body = manifest.setdefault('body', {})
    pip_spec = (body.get('install') or {}).get('pip') or ''
    answer = settled.get('environment') or {}
    if settled.get('constraints'):
        body['constraints'] = {**(body.get('constraints') or {}), **settled['constraints']}
        # Ce qu'elle apporte de neuf, posé d'abord, chacun SA librairie (`settle_brought_first`,
        # 2026-12-24) : le `requires` de l'enveloppe, que `install_library` installe avant elle.
        refs = [{'key': spec_distribution(pin), 'kind': 'library'}
                for pin in settled.get('requires') or ()]
        known = {(r.get('kind'), r.get('key')) for r in manifest.get('requires') or ()
                 if isinstance(r, dict)}
        manifest['requires'] = (list(manifest.get('requires') or [])
                                + [r for r in refs if ('library', r['key']) not in known])
        if not manifest['requires']:
            manifest.pop('requires')
    elif answer and pip_spec and not answer.get('refusal'):
        body.setdefault('install', {})['environments'] = {answer['environment']: pip_spec}
    else:
        return manifest
    manifest['source'] = {**(manifest.get('source') or {}), 'type': 'authored'}
    return manifest


def corpus_library_by_distribution(folder) -> dict:
    """`{distribution: manifeste}` des librairies du corpus (`folder`), par la distribution de leur
    `install.pip` — la première déclarée gagne."""
    import json as _json

    found = {}
    for path in sorted(folder.glob('*.json')) if folder.is_dir() else ():
        try:
            data = _json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        own = spec_distribution(((data.get('body') or {}).get('install') or {}).get('pip') or '')
        if own:
            found.setdefault(own, data)
    return found


def set_environment_spec(install: dict, environment: str, spec: str, absent: bool = False) -> None:
    """Écrit `spec` pour `environment` dans un `body.install`, sans changer où la librairie VIT
    (`Library.targets` lit `install.pip` : la version d'un environnement déclaré → elle ne vit que là ;
    une autre → la référence la porte aussi). Deux cas où écrire la seule ligne de l'environnement le
    changerait (2026-12-29) : la référence se retrouve à la MÊME version que lui → elle se déclare
    aussi ; une librairie qui ne vit QUE là change de version → `install.pip` suit. `absent` : une
    librairie installée nulle part, qui ne vivra que dans `environment`."""
    from wama.common.utils.service_supervision import reference_environment

    def version(pin: str) -> str:
        return pin.partition('==')[2]
    declared, own, reference = (dict(install.get('environments') or {}), install.get('pip') or '',
                                reference_environment())
    in_reference = bool(own) and not absent and (
        reference in declared or version(own) not in map(version, declared.values()))
    if environment == reference:
        install['pip'] = own = spec
        if reference in declared:
            declared[reference] = spec
    else:
        declared[environment] = spec
    if declared and reference not in declared:
        if in_reference and version(own) in map(version, declared.values()):
            declared[reference] = own
        elif not in_reference and version(own) not in map(version, declared.values()):
            install['pip'] = spec
    if declared:
        install['environments'] = declared


def revise_environments(current: dict, proposed: dict) -> tuple:
    """Le crochet `ManifestKind.revise` d'une librairie : la version qu'un environnement À PART déclare
    déjà y est remplacée par celle que la route a mesurée pour lui (`apart_manifests`, l'environnement
    existant qui se met à jour) — `(corps révisé, [{path, current, proposed}])`, par le geste des mises à
    jour (`set_environment_spec`). Jamais la RÉFÉRENCE, qui ne se met pas à jour ainsi, ni une autre
    distribution que celle déclarée : ces écarts restent des divergences, montrées et non appliquées.

    Le manque vécu (2026-12-29, Cohere) : l'environnement existant porte `transformers==5.22.2`, la pile
    mesurée 5.27.1 ; valider ne comblait que des vides, et la file n'offrait pas « Valider »."""
    import copy

    from wama.common.utils.service_supervision import reference_environment
    revised = copy.deepcopy(current)
    install = revised.get('install') if isinstance(revised.get('install'), dict) else {}
    wanted = (proposed.get('install') or {}).get('environments') or {}
    before = copy.deepcopy(install)
    for name, spec in wanted.items():
        declared = (install.get('environments') or {}).get(name)
        if (declared and spec and declared != spec and name != reference_environment()
                and spec_distribution(declared) == spec_distribution(spec)):
            set_environment_spec(install, name, spec)

    def facts(body: dict) -> dict:
        return {'body.install.pip': body.get('pip'),
                **{f'body.install.environments.{n}': s for n, s in (body.get('environments') or {}).items()}}
    was, now = facts(before), facts(install)
    return revised, [{'path': path, 'current': was.get(path), 'proposed': value}
                     for path, value in now.items() if value != was.get(path)]


def companion_manifests(settled: dict) -> tuple:
    """Les manifestes des AUTRES librairies de la pile d'un environnement à part — neuf, ou existant
    qui se met à jour (`environment_answer`, `companions`) — chacune déclarée dans cet environnement, à
    la version mesurée, qui y remplace celle qu'elle déclarait : `(manifestes, notes)`. Le manifeste est
    celui du corpus quand il existe, sinon celui que la route extrait du paquet installé dans la
    référence (`extract_library`, comme `manifest_export`), et pour une distribution qu'elle ne porte pas, celui que PyPI publie (`published_manifest`, 2026-12-28 : quatre
    des onze paquets de la pile de Cohere) ; sans réponse de PyPI, la note le dit, et la
    construction refusera de l'écrire tant qu'elle n'est pas déclarée. Comme une dorsale vient avec
    son adaptateur : chacune se valide, et sans elles la pile ne se construit pas."""
    import copy

    from wama.common.manifests.corpus import corpus_folder

    answer = settled.get('environment') or {}
    environment = answer.get('environment') or ''
    folder = corpus_folder('library')
    if settled.get('requires'):
        # Ce qu'elle apporte de neuf dans la RÉFÉRENCE (`settle_brought_first`, 2026-12-24) : des
        # paquets absents, donc rien à extraire — chacun se déclare par SA proposition, à la version
        # mesurée ; un manifeste du corpus qui en déclare une autre ne la remplace pas.
        notes = []
        for pin in settled['requires']:
            data = corpus_library_by_distribution(folder).get(spec_distribution(pin))
            declared = (((data or {}).get('body') or {}).get('install') or {}).get('pip') or ''
            if declared.partition('==')[2] != pin.partition('==')[2]:
                notes.append(f"{pin} : à proposer (run_librarian --dist {pin.partition('==')[0]}"
                             f" --version {pin.partition('==')[2]}) et valider AVANT elle — elle le "
                             "requiert" + (f" (le corpus déclare {declared})" if declared else ''))
        return [], notes
    if not environment or answer.get('refusal'):
        return [], []
    by_distribution = corpus_library_by_distribution(folder)
    manifests, notes = [], []
    for pin in answer.get('companions') or ():
        distribution = spec_distribution(pin)
        manifest, published = copy.deepcopy(by_distribution.get(distribution)), False
        if manifest is None:
            try:
                manifest = extract_library(distribution)
                published = not manifest
                manifest = manifest or published_manifest(pin)
            except Exception:  # noqa: BLE001 — la note dit ce qui manque, rien n'est deviné
                manifest = None
        if not manifest:
            notes.append(f"{pin} : aucune librairie au corpus, ni paquet dans la référence, ni fiche lue sur PyPI — à "
                         f"proposer (run_librarian) avant de construire « {environment} »")
            continue
        install = manifest.setdefault('body', {}).setdefault('install', {})
        name = (install.get('pip') or '').split('==')[0] or distribution
        set_environment_spec(install, environment, f"{name}=={pin.split('==', 1)[1]}", absent=published)
        # Sans rôle connu, celui que la spec donne aux DÉPENDANCES d'un moteur (`WAMA_MANIFEST_SPEC §6bis.2`) :
        # « Valider » l'écrit au corpus, où chaque librairie en déclare un.
        identity = manifest['body'].setdefault('identity', {})
        identity['role'] = identity.get('role') or 'engine'
        manifest['source'] = {**(manifest.get('source') or {}), 'type': 'authored'}
        manifests.append(manifest)
    return manifests, notes


def apart_manifests(spec: str) -> tuple:
    """`(manifestes, notes)` qui déclarent `spec` (`nom==version`), une librairie que WAMA porte DÉJÀ
    à d'autres versions, dans un environnement À PART — le sien d'abord, puis le reste de la pile
    mesurée (`environment_answer` : l'environnement EXISTANT le plus proche, essayé ; un neuf en dernier
    recours). Le manifeste est celui du corpus, augmenté de cet environnement :
    les versions déclarées ailleurs restent. Le rôle ordinaire mesure d'abord dans la RÉFÉRENCE, et
    peut répondre des contraintes pour elle, que « Valider » poserait sur la version qui y vit
    (2026-12-28, cohere-transcribe-2.0). Pile refusée, ou dont un paquet ne se déclare pas (la construction
    la refuserait) : aucun manifeste, les notes disent pourquoi."""
    from wama.model_manager.services.model_installer import environment_answer
    answer = environment_answer(spec, {})
    if answer.get('refusal'):
        return [], [answer['note']]
    stack = [spec, *(answer.get('companions') or ())]
    manifests, notes = companion_manifests({'environment': {**answer, 'companions': stack}})
    own = spec_distribution(spec)
    if len(manifests) < len(stack) or spec_distribution(
            ((manifests[0].get('body') or {}).get('install') or {}).get('pip') or '') != own:
        return [], [answer['note'], *notes]
    return manifests, [answer['note'], *notes]


def write_back_library(manifest: dict, *, apply: bool = False) -> dict:
    """Projette un manifeste `library` vers le registre `Library`. Retourne le plan (dry-run)
    ou le résultat appliqué. Idempotent : re-projeter un manifeste inchangé ne change rien."""
    from django.db import transaction
    from wama.common.models import Library

    key = manifest.get('key') or ''
    if not key:
        return {'library': None, 'error': "manifeste sans `key`"}
    body = manifest.get('body') or {}

    voulu = {champ: calc(manifest, body) for champ, calc in _CHAMPS_PROJETES}
    existant = Library.objects.filter(key=key).first()
    actuel = {champ: getattr(existant, champ) for champ, _ in _CHAMPS_PROJETES} if existant else None
    deltas = {c: {'de': (actuel or {}).get(c), 'vers': v}
              for c, v in voulu.items() if actuel is None or actuel.get(c) != v}
    # Un environnement que la librairie déclare et que WAMA ne connaît pas encore : la projection
    # l'AJOUTE à `scripts/wama_services.sh` (décision de Fabien du 2026-12-06 — c'est la route qui
    # l'écrit quand un administrateur valide, jamais une main). Le construire est l'étape suivante.
    from wama.common.utils.service_supervision import add_environment, declared_environments
    known = declared_environments()
    new_environments = sorted(name for name in voulu['environment_specs'] if name not in known)

    if not apply:
        return {'library': key, 'created': existant is None,
                'would_change': sorted(deltas), 'target': voulu,
                **({'would_add_environments': new_environments} if new_environments else {}),
                'preserved': ['is_allowed', 'is_installed', 'installed_version',
                              'installed_versions', 'extra_info']}

    with transaction.atomic():
        obj, cree = Library.objects.update_or_create(key=key, defaults=voulu)
    added = [name for name in new_environments if add_environment(name)]
    return {'library': key, 'created': cree, 'changed': sorted(deltas),
            **({'added_environments': added} if added else {}),
            'preserved': {'is_allowed': obj.is_allowed, 'is_installed': obj.is_installed}}


def un_write_back_library(manifest: dict, *, apply: bool = False) -> dict:
    """Retire l'entrée de registre créée par la projection (réversibilité, SPEC §2.1).
    Ne touche à rien si la librairie est INSTALLÉE : on ne rend pas orphelin un paquet présent."""
    from wama.common.models import Library

    key = manifest.get('key') or ''
    obj = Library.objects.filter(key=key).first()
    if obj is None:
        return {'library': key, 'removed': False, 'reason': 'absent du registre'}
    if obj.is_installed:
        return {'library': key, 'removed': False,
                'reason': 'librairie installée — retrait du registre refusé'}
    if not apply:
        return {'library': key, 'would_remove': True}
    obj.delete()
    return {'library': key, 'removed': True}


def library_acceptances(manifest: dict) -> list:
    """Ce qu'un administrateur ACCEPTE en validant ce manifeste — les écarts à une installation
    ordinaire que la route a calculés (`settle_library_constraints`) et que seul un humain décide.
    Montré par la file « Propositions à valider » (`proposals.plan`) : jusqu'au 2026-12-24, « à
    accepter en validant » ne s'y lisait nulle part (Fabien, en validant onnx2torch-py313 : « je
    n'ai rien eu à accepter »)."""
    body = manifest.get('body') or {}
    constraints = body.get('constraints') if isinstance(body.get('constraints'), dict) else {}
    install = body.get('install') if isinstance(body.get('install'), dict) else {}
    from wama.common.utils.service_supervision import environment_built, reference_environment
    said = []
    for name in constraints.get('unmet_requirements') or ():
        said.append(f"exigence non tenue : {name} — la librairie le demande, l'environnement garde "
                    "ce qu'il a (mesurer sur la pile après l'installation)")
    if constraints.get('no_deps'):
        said.append("installée sans ses dépendances (`no_deps`) : celles de l'environnement servent")
    if constraints.get('pip'):
        said.append(f"versions figées à l'installation : {', '.join(constraints['pip'])}")
    if constraints.get('build_isolation') is False:
        said.append("construite contre les paquets de l'environnement (`--no-build-isolation`)")
    for name, spec in (install.get('environments') or {}).items():
        said.append(f"{spec} dans l'environnement principal « {name} »" if name == reference_environment()
                    else f"{spec} dans l'environnement à part « {name} » : "
                         + ("il existe déjà, l'installation le met à jour" if environment_built(name)
                            else "il n'existe pas encore, l'installation le construit"))
    required = [ref.get('key') for ref in manifest.get('requires') or ()
                if isinstance(ref, dict) and ref.get('kind') == 'library']
    if required:
        said.append(f"installe d'abord les librairies requises : {', '.join(required)}")
    return said


register_kind(ManifestKind(
    kind='library',
    validate=validate_library_body,
    extract=extract_library,
    write_back=write_back_library,
    un_write_back=un_write_back_library,
    accepts=library_acceptances,
    revise=revise_environments,
    description="Brique logicielle externe (dépôt/licence/version/install/entry points). "
                "Extraite des métadonnées du paquet installé ; les contraintes fines "
                "relèvent du rôle wama-dev-ai (SPEC §7.4-4). PROJECTION → registre `Library` "
                "(hors allowlist `is_allowed` et hors état runtime, volontairement).",
))
