"""Bac à sable d'apps — jumelles EXÉCUTABLES (route §10.3, marche S, actée Fabien 2026-08-18).

  python manage.py app_sandbox create converter        # → jumelle TÉMOIN `converter_01`
  python manage.py app_sandbox remove converter_01     # migrate zero + retrait complet
  python manage.py app_sandbox list

Étape S1 (jumelle TÉMOIN) : COPIE du code réel sous un label suffixé `_NN` — prouve la
plomberie de coexistence (INSTALLED_APPS/urls/gating/catalogue injectés depuis
`wama/sandbox_apps.json`, tables Django séparées par app_label) et livre le banc de
comparaison (Playwright côte à côte + diff dé-suffixé). L'étape S2 substituera un à un les
fichiers copiés par les fichiers GÉNÉRÉS (gabarits codegen/) — le diff copie↔généré devient
le détecteur des trous.

Renommages MÉCANIQUES appliqués aux fichiers texte du package (py/html/js/css) :
  1. `wama.converter`   → `wama.converter_01`   (modules, noms de tâches Celery)
  2. `'converter'`      → `'converter_01'`      (app id QUOTÉ EXACT : app_access, registres
                                                 preview/detail, app_name, cache keys)
  3. `'converter:`      → `'converter_01:`      (reverse()/{% url %} namespacés)
  4. `'converter/`      → `'converter_01/`      (chemins templates/static de l'app)
  + renommage des dossiers templates/<app>/ et static/<app>/.
La jumelle RÉFÉRENCE le monde (briques common, catalogue, workers) — les références des
AUTRES modules vers l'app source ne sont jamais touchées (hors package).

Migrations : les migrations de la source ne sont PAS copiées (leurs dépendances internes
portent l'ancien app_label) — `makemigrations <label>` FRAIS en sous-process (le process
courant ne connaît pas encore la jumelle), puis `migrate <label>` → tables `<label>_*`
vierges. Drop symétrique : `migrate <label> zero` AVANT le retrait du registre/package.

⚠ Après create/remove : REDÉMARRER gunicorn/workers (INSTALLED_APPS est lu au boot).
"""
from __future__ import annotations

import copy
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from wama.common.sandbox import (
    LABEL_RE, REGISTRY_PATH, app_contributors, exposed_names, is_test_module, load_registry, manifest_key, save_registry,
)
# Le bilan d'une suite : une seule lecture, celle que la preuve d'une proposition prend aussi.
from wama.common.services.dev_write_rules import parse_test_run

WAMA_DIR = Path(__file__).resolve().parents[3]          # …/wama
BASE_DIR = WAMA_DIR.parent
TEXT_EXT = {'.py', '.html', '.js', '.css', '.md', '.txt', '.json'}
SKIP_DIRS = {'__pycache__', 'migrations', '.pytest_cache'}

#: Cibles substituables (étape S2) : fichier ← gabarit codegen (render_*(manifest) → (src, raison)).
#: L'ordre du dict = l'ordre RECOMMANDÉ de substitution (du plus conventionnel au plus spécifique).
_SUBSTITUTABLE = {
    'apps':   ('apps.py',   'wama.common.manifests.codegen.apps_gen',   'render_apps'),
    'urls':   ('urls.py',   'wama.common.manifests.codegen.urls_gen',   'render_urls'),
    'models': ('models.py', 'wama.common.manifests.codegen.models_gen', 'render_models'),
    # `params` AVANT views/templates dans l'ordre recommandé : les deux consomment PARAMS_JSON,
    # et une jumelle qui garde sa COPIE de params.py mesure un schéma périmé (converter_01 :
    # copie d'avant le 18/08, sans le contexte 'panel' → volet PARAMÈTRES vide, 31/08).
    'params': ('params.py', 'wama.common.manifests.codegen.params_gen', 'render_params'),
    'tasks':  ('tasks.py',  'wama.common.manifests.codegen.tasks_gen',  'render_tasks'),
    # Le PIPELINE d'une app à plusieurs process (2026-10-05, patron composer) — rendu seulement
    # quand l'app en déclare un (`pipeline_decl`) ; sinon la cible n'a rien à générer.
    'function_specs': ('function_specs.py', 'wama.common.manifests.codegen.function_specs_gen',
                       'render_function_specs'),
    # Les SURFACES (pages d'édition composées de briques, 2026-10-13) — rendues seulement quand le
    # manifeste en déclare (facette `surfaces`) ; le bouton ✎ de la card suit (`templates`).
    'surfaces': ('surfaces.py', 'wama.common.manifests.codegen.surfaces_gen', 'render_surfaces'),
    'views':  ('views.py',  'wama.common.manifests.codegen.views_gen',  'render_views'),
    # Multi-fichiers (le gabarit rend un DICT nom→contenu) : écrits sous templates/<label>/.
    'templates': ('templates/', 'wama.common.manifests.codegen.templates_gen', 'render_index'),
    # `base.html` d'app (2026-09-30) : d'office à la création DE ZÉRO ; pour une jumelle, cible
    # OPT-IN — son base.html COPIÉ porte encore du propre à l'app (cf. `render_base`).
    'base':   ('templates/', 'wama.common.manifests.codegen.templates_gen', 'render_base'),
}


#: La GLU COPIÉE d'une jumelle, qu'aucun gabarit n'écrit et qu'aucun geste ne remplit : elle SUIT
#: sa source (`substitute <jumelle> <cible>` → `_resync_copied`). `cible → (nom de premier niveau
#: dans le paquet, ce que c'est)`. `utils` le 2026-12-01 ; `backends` et les scénarios nocturnes le
#: 2026-12-03 : la route audio de `enhancer_01` et son scénario gardaient la copie d'avant le
#: passage de la restauration audio par le modèle, et tenaient en vie deux noms de transition.
COPIED_GLUE = {
    'utils': ('utils', 'son utils/'),
    'backends': ('backends', 'son backends/'),
    'nightly': ('nightly_scenarios.py', 'ses scénarios nocturnes'),
    # Les commandes de gestion COPIÉES (`transcriber_01/management/commands/asr_eval_corpus.py`).
    'management': ('management', 'ses commandes de gestion'),
    # Ses FONCTIONS hors card et ses producteurs de pistes (2026-12-14) : `composer_01` et
    # `converter_01` gardaient les gestes de leurs pistes tels qu'à leur naissance, quand la source
    # est passée à la liste commune (`catalog/marks.CUT_GESTURES`).
    'functions': ('functions.py', 'ses fonctions et ses producteurs de pistes'),
    # Ses SERVICES (2026-12-16) : `synthesizer_01` gardait le `services.py` de sa naissance, qui
    # importait `extract_text_from_file`, retiré de la source le 2026-12-01 (un seul lecteur de
    # document) — tout envoi à la jumelle échouait (`tests_send_to_settings`).
    'services': ('services.py', 'ses services'),
    # Son ADMIN (2026-12-21) : `imager_01` gardait l'admin de sa naissance, qui cite
    # `duration_display`, alias retiré de la source — ses modèles GÉNÉRÉS (sans cet alias)
    # échouaient au `check` et ne pouvaient suivre aucun champ neuf (`translation_model`).
    'admin': ('admin.py', 'son admin'),
}


def _next_label(base: str) -> str:
    taken = {e['label'] for e in load_registry()}
    for n in range(1, 100):
        label = f'{base}_{n:02d}'
        if label not in taken and not (WAMA_DIR / label).exists():
            return label
    raise CommandError(f"Plus d'indice libre pour {base} (01..99 pris ?)")


_FIELD_CALL_RE = re.compile(
    r'(ForeignKey|OneToOneField|ManyToManyField)\(\s*(?:to\s*=\s*)?'
    r'(?P<target>[A-Za-z_][\w.]*|\'[^\']+\'|"[^"]+")', re.S)


def _patch_related_names(text: str, label: str) -> str:
    """models.py de la jumelle : suffixe les `related_name` des relations vers des modèles
    EXTERNES au package (User…) — ce sont eux qui portent la collision d'accesseur inverse
    (E304/E305 mesurés au pilote converter). Les relations INTERNES gardent leur nom : le
    code de l'app consomme ses propres accesseurs (`batch.items` — vérifié au pilote)."""
    internal = set(re.findall(r'^class\s+(\w+)\(', text, re.M))
    internal_lower = {c.lower() for c in internal}

    def _is_internal(target: str) -> bool:
        t = target.strip('\'"').split('.')[-1]
        return t == 'self' or t in internal or t.lower() in internal_lower

    out, pos = [], 0
    # `related_query_name` porte la même collision que `related_name` (E305 : nom de requête
    # inverse) — enhancer.UserSettings déclare les deux ; seul le premier était suffixé, et la
    # jumelle enhancer_01 échouait au check dès sa création (2026-10-07).
    for m in re.finditer(r"(related_(?:query_)?name)\s*=\s*(['\"])(\w+)\2", text):
        # Le champ propriétaire = le dernier appel de relation AVANT ce related_name.
        calls = list(_FIELD_CALL_RE.finditer(text, 0, m.start()))
        # Cible RÉELLE : le `to=` DANS l'appel COMPLET prime (code généré = kwargs
        # alphabétiques : `to=` vient APRÈS related_name — une fenêtre arrêtée au
        # related_name le manquait, sur-suffixage mesuré ×2 au pilote S2) ; repli sur le
        # token positionnel (code réel copié : classe en 1er argument).
        target = ''
        if calls:
            debut = calls[-1].end()
            prof, fin = 1, debut
            while fin < len(text) and prof:
                if text[fin] == '(':
                    prof += 1
                elif text[fin] == ')':
                    prof -= 1
                fin += 1
            m_to = re.search(r"to\s*=\s*['\"]([\w.]+)['\"]", text[calls[-1].start():fin])
            target = m_to.group(1) if m_to else calls[-1].group('target')
        external = bool(target) and not _is_internal(target)
        out.append(text[pos:m.start()])
        if external:
            kw, q, name = m.group(1), m.group(2), m.group(3)
            out.append(f'{kw}={q}{name}_{label}{q}')
        else:
            out.append(m.group(0))
        pos = m.end()
    out.append(text[pos:])
    return ''.join(out)


#: Ce qui ressemble à un namespace d'URL mais désigne un MODÈLE DU CATALOGUE — et ne se
#: substitue donc JAMAIS. ⚠ Défaut MESURÉ le 2026-09-19, révélé par le stage `suite` : la règle
#: « namespaces d'URL » (`'composer:`) attrapait aussi les clés de catalogue, et les jumelles
#: cherchaient leur modèle sous une clé FANTÔME (`composer_01:minimax-music3`, jamais catalogué)
#: tout en enregistrant leurs statistiques de runtime dessous. Les deux tests rouges de
#: `composer_01` n'étaient pas faux : ils étaient le MESSAGER.
#:
#: ⭐ LE PRINCIPE : **une jumelle partage les MODÈLES de sa source.** Elle a ses propres tables
#: (`app_label`, `related_name`, ses URL, ses gabarits), mais pas ses propres poids — il n'y a
#: qu'un jeu de fichiers sur le disque, catalogué sous la clé de l'app SOURCE. Substituer la clé
#: fabriquait un second modèle qui n'existe pas.
#:
#: Le motif DISCRIMINANT est mesuré, pas supposé : une clé de catalogue est construite par
#: f-string (`f'composer:{self.model}'` — 5 occurrences dans 2 jumelles) ou écrite en
#: `model_key='composer:…'` (les tests) ; un namespace d'URL est une chaîne CLOSE sans `f`
#: (`'composer:generate'`, `{% url "composer:batch_preview" %}`).
_CATALOG_KEY_PATTERNS = (
    r'f{q}{src}:',            # f-string : `f'composer:{...}'`, `f'imager:img:{...}'`
    r'model_key={q}{src}:',   # clé littérale : `model_key='composer:minimax-music3'`
)


def _surface_renames(src: str, dst: str) -> list:
    """`[(surface de la source, surface de la jumelle)]` — la règle du bac à sable
    (`sandbox.surface_pairs`), que lisent aussi les registres qui servent une jumelle."""
    try:
        from wama.common.sandbox import surface_pairs
        return surface_pairs(src, dst)
    except Exception:
        return []


def _rename_text(text: str, src: str, dst: str) -> str:
    """Les 4 familles de renommage — quotes simples ET doubles, ordre du plus spécifique
    au plus général (le `wama.` d'abord, sinon le quoté exact le casserait).

    ⚠ Les clés de CATALOGUE DE MODÈLES sont MASQUÉES avant substitution et rendues après :
    voir `_CATALOG_KEY_PATTERNS` — une jumelle partage les modèles de sa source.
    """
    # Masquage : chaque clé de catalogue devient un jeton que les `replace` ne peuvent pas voir.
    frozen, tokens = text, {}
    for i, raw in enumerate(_CATALOG_KEY_PATTERNS):
        for q in ("'", '"'):
            pattern = raw.format(q=re.escape(q), src=re.escape(src))
            for found in set(re.findall(pattern, frozen)):
                token = f'\x00CATALOGKEY{i}_{len(tokens)}\x00'
                tokens[token] = found
                frozen = frozen.replace(found, token)

    frozen = frozen.replace(f'wama.{src}', f'wama.{dst}')
    for q in ("'", '"'):
        frozen = frozen.replace(f'{q}{src}:', f'{q}{dst}:')    # namespaces d'URL
        frozen = frozen.replace(f'{q}{src}/', f'{q}{dst}/')    # chemins templates/static
        frozen = frozen.replace(f'{q}{src}.', f'{q}{dst}.')    # réfs par app_label ('converter.Model'
                                                               #  des FK sérialisées — facette data S2)
        frozen = re.sub(rf'{q}{re.escape(src)}{q}', f'{q}{dst}{q}', frozen)  # app id exact
        # Les clés que ses domaines à routes propres en dérivent (`app_modes.surface_name` :
        # `enhancer.audio`, déjà suivies par la règle `'<src>.` ci-dessus) — clés de registres (détail, aperçu), de progression, de tâche. Non
        # renommées, la jumelle s'inscrivait sous la surface de sa source et, dans un même
        # processus, prenait la place du vrai domaine audio (2026-11-17).
        for surface_src, surface_dst in _surface_renames(src, dst):
            frozen = re.sub(rf'{q}{re.escape(surface_src)}{q}', f'{q}{surface_dst}{q}', frozen)

    for token, original in tokens.items():                     # démasquage à l'identique
        frozen = frozen.replace(token, original)
    return frozen


def _copy_package(src: str, dst: str, only: str = '') -> list:
    """Copie wama/<src> → wama/<dst> avec renommages ; retourne la liste des fichiers écrits.
    `only` borne la copie à UN dossier de premier niveau (`static`, resynchronisation d'une
    jumelle : le même geste que sa création, rien d'autre — 2026-10-12) — ou, `only='tests'`, aux
    seuls modules de TEST (`sandbox.is_test_module`, 2026-11-27 : l'oracle de convergence suit sa
    source, comme le static)."""
    from wama.common.sandbox import is_test_module
    src_dir, dst_dir = WAMA_DIR / src, WAMA_DIR / dst
    written = []
    for path in sorted(src_dir.rglob('*')):
        rel = path.relative_to(src_dir)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if only == 'tests':
            if path.is_dir() or not is_test_module(rel.parts):
                continue
        elif only and rel.parts[0] != only:
            continue
        # Dossiers d'app dans templates/ et static/ : renommés vers le label jumeau.
        parts = list(rel.parts)
        for i in range(len(parts) - 1):
            if parts[i] in ('templates', 'static') and parts[i + 1] == src:
                parts[i + 1] = dst
        target = dst_dir / Path(*parts)
        if path.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() in TEXT_EXT:
            try:
                out = _rename_text(path.read_text(encoding='utf-8'), src, dst)
                if rel.name == 'models.py':
                    out = _patch_related_names(out, dst)
                target.write_text(out, encoding='utf-8')
            except UnicodeDecodeError:
                shutil.copy2(path, target)
        else:
            shutil.copy2(path, target)
        written.append(target)
    if only:
        return written
    # Dossier migrations FRAIS (package sans migrations = app non migrable).
    mig = dst_dir / 'migrations'
    mig.mkdir(exist_ok=True)
    (mig / '__init__.py').write_text('', encoding='utf-8')
    return written


#: Les fichiers qu'une jumelle doit avoir GÉNÉRÉS pour être convergée (`converge`).
CONVERGENCE_TARGETS = ('params', 'apps', 'urls', 'views', 'templates', 'tasks', 'models')


def _package_trees(label: str) -> dict:
    """`{chemin relatif au paquet : arbre AST}` de chaque `.py` de la jumelle hors migrations, dans
    l'ordre des chemins — la lecture commune des juges de substitution, qui en retirent chacun ce
    qui n'est pas leur lecteur (tests copiés, le `models.py` jugé). Un fichier insyntaxique est
    sauté : c'est le problème d'un AUTRE juge (compile)."""
    import ast
    base = WAMA_DIR / label
    trees = {}
    for p in sorted(base.rglob('*.py')):
        rel = p.relative_to(base)
        if 'migrations' in rel.parts:
            continue
        try:
            trees[rel] = ast.parse(p.read_text(encoding='utf-8'))
        except SyntaxError:
            continue
    return trees


def _imports_intra_paquet_non_resolus(label: str) -> list:
    """Juge GÉNÉRIQUE de cohérence du paquet jumeau (2026-09-03, demande Fabien : « qu'une
    nouvelle génération ne redécouvre pas les mêmes problèmes »).

    La CLASSE du défaut `PARAMS` (params généré n'exposant plus un symbole que le models
    COPIÉ importait — ImportError au rendu de chaque card, invisible du smoke à file vide) :
    un fichier substitué doit continuer d'exposer TOUT ce que les fichiers copiés lui
    importent. Vérifié par AST sur tout le paquet, y compris les imports PARESSEUX dans les
    fonctions/properties (c'est là que vivait le défaut — un simple import de module ne
    l'aurait jamais levé). Rend la liste des `from .x import Y` sans `Y` chez la cible.
    """
    import ast
    prefixe = f'wama.{label}'

    arbres = _package_trees(label)
    # la lecture commune (`sandbox.exposed_names`)
    exposes = {'.'.join(rel.with_suffix('').parts): exposed_names(arbre)
               for rel, arbre in arbres.items()}

    manquants = []
    for rel, arbre in arbres.items():
        # Les tests COPIÉS de l'original ne sont pas du code d'exécution : ils visent la glu par
        # ses noms privés, et ils mesurent la convergence (`converge`), pas une substitution.
        if is_test_module(rel.parts):
            continue
        for n in ast.walk(arbre):
            if not isinstance(n, ast.ImportFrom):
                continue
            if n.level:                                   # from .params / from ..utils
                pkg = list(rel.parent.parts)
                pkg = pkg[:len(pkg) - (n.level - 1)] if n.level > 1 else pkg
                if len(pkg) < 0:
                    continue
                mod = '.'.join(pkg + (n.module.split('.') if n.module else []))
            elif n.module and n.module.startswith(prefixe + '.'):
                mod = n.module[len(prefixe) + 1:]
            elif n.module == prefixe:
                mod = '__init__'
            else:
                continue                                  # import EXTERNE au paquet
            cle = mod if mod in exposes else f'{mod}.__init__'
            if cle not in exposes:
                continue                                  # module absent → vu par check/compile
            parent = '' if mod in ('__init__', '') else f'{mod}.'
            for a in n.names:
                # `from wama.<jumelle> import tasks` importe un SOUS-MODULE, pas un symbole
                # de `__init__` (faux positif mesuré sur anonymizer_01, 2026-10-07).
                sous_module = f'{parent}{a.name}'
                if sous_module in exposes or f'{sous_module}.__init__' in exposes:
                    continue
                if a.name != '*' and a.name not in exposes[cle]:
                    manquants.append(
                        f"{rel.as_posix()} : "
                        f"from {'.' * n.level}{n.module or ''} import {a.name} — absent de {cle}")
    return manquants


def _declared_paths_unresolved(label: str) -> list:
    """Juge GÉNÉRIQUE : une DÉCLARATION par chaîne vers le paquet jumeau doit résoudre
    (2026-10-19).

    Le juge des imports ne voit que les `import` ; une déclaration nomme sa fonction par CHAÎNE —
    `WAMA_INGEST['derive']` (`wama.<jumelle>.tasks._fn`), `ProcessSpec.eta` / `result` et
    `FunctionSpec.impl` (`<jumelle>.tasks:fn`) — et se résout seulement à l'exécution. Vécu le
    2026-10-18 sur `converter_01` : `tasks` généré « tenait » (check, smokes verts) pendant que le
    `derive` déclaré par son modèle pointait une fonction absente ; seul `tests_source_ingest`, dans
    la suite complète, l'a vu. Une chaîne est lue comme déclaration si elle n'est QUE le chemin
    (une phrase qui en cite un ne compte pas), sous l'une des deux formes de chemin : préfixée
    `wama.`, ou `module:attribut` — une clé de catalogue (`<app>.convert`) a l'allure d'un chemin
    sans en être un. Résolution SANS RIEN IMPORTER (`sandbox.resolves`)."""
    import ast
    from wama.common.manifests.codegen.tasks_gen import split_declared_path
    from wama.common.sandbox import resolves
    app = re.escape(label)
    shape = re.compile(rf'wama\.{app}(?:\.\w+)+(?::\w+)?|(?:wama\.)?{app}(?:\.\w+)+:\w+')
    trees = {rel: tree for rel, tree in _package_trees(label).items()
             if not is_test_module(rel.parts)}
    # Le NOM qu'une tâche Celery se donne (`@shared_task(name='wama.<app>.<geste>')`) a l'allure
    # d'un chemin sans en être un (mesuré sur synthesizer et transcriber) : ni lui, ni ce qui le cite.
    task_names = {kw.value.value for tree in trees.values() for n in ast.walk(tree)
                  if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                  for d in n.decorator_list if isinstance(d, ast.Call) for kw in d.keywords
                  if kw.arg == 'name' and isinstance(kw.value, ast.Constant)
                  and isinstance(kw.value.value, str)}
    found = []
    for rel, tree in trees.items():
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Constant) and isinstance(n.value, str)
                    and shape.fullmatch(n.value)) or n.value in task_names:
                continue
            module, name, _ = split_declared_path(n.value)
            if not resolves(f'{module}.{name}', root=WAMA_DIR):
                found.append(f'{rel.as_posix()}:{n.lineno} {n.value!r}')
    return found


def _class_members(class_node) -> set:
    """Noms qu'une classe de modèle DÉFINIT dans son corps : méthodes, properties, attributs
    de classe et champs. `Meta` et les dunders n'en sont pas (aucun lecteur ne les cite)."""
    import ast
    names = set()
    for n in class_node.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(n.name)
        elif isinstance(n, ast.Assign):
            names.update(t.id for t in n.targets if isinstance(t, ast.Name))
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            names.add(n.target.id)
    return {x for x in names if not (x.startswith('__') and x.endswith('__'))}


def _inherited_members(tree) -> set:
    """Ce que les classes d'un `models.py` HÉRITENT : `models.Model` et chaque base importée
    (les mixins de `wama.common.models`), résolues par leur import réel — un membre que le
    généré tient de son mixin n'est pas perdu."""
    import ast
    import importlib
    from django.db import models as dj_models
    inherited = set(dir(dj_models.Model))
    imported = {}
    for n in tree.body:
        if isinstance(n, ast.ImportFrom) and n.module and not n.level:
            for a in n.names:
                imported[a.asname or a.name] = (n.module, a.name)
    for n in tree.body:
        if not isinstance(n, ast.ClassDef):
            continue
        for b in n.bases:
            if isinstance(b, ast.Name) and b.id in imported:
                mod, name = imported[b.id]
                try:
                    inherited.update(dir(getattr(importlib.import_module(mod), name)))
                except Exception:
                    continue
    return inherited


def _lost_model_members_read(label: str) -> list:
    """Juge GÉNÉRIQUE : un membre de modèle que le `models.py` COPIÉ portait, que le GÉNÉRÉ
    n'a plus, et qu'un autre fichier de la jumelle LIT encore (2026-10-07).

    Classe du défaut : la glu d'un modèle (properties, méthodes, constantes de classe) n'est
    pas dans la facette `data` — le générateur ne l'émet pas, c'est le trou de la marche B.
    Mesuré sur `converter_02` : `models` généré « tenait » (check, smokes de page et de card
    verts) pendant que le `tasks.py` et le `utils/cross_app.py` copiés lisaient
    `job.options`, `job.cross_app_options` et `job.CHAMPS_CROSS_APP` — AttributeError au
    premier lancement, invisible de tout juge qui ne lance pas de tâche. Le juge des imports
    ne le voit pas : un membre de modèle se LIT, il ne s'importe pas.

    Le receveur d'un attribut n'est pas typé : on ne retient comme perdu qu'un nom absent de
    TOUTES les classes générées, de leurs bases, et des attributs que les vues posent par
    leur nom (`_set_unless_property(item, 'gear_data', …)`, `setattr`) — un nom encore
    porté ailleurs ne lève pas. Les gabarits sont lus dans leurs balises `{{ }}`/`{% %}`
    seulement (le JS inline a ses propres `.options`). Rend `fichier:ligne .nom`.
    """
    import ast
    import re
    base = WAMA_DIR / label
    current, temoin = base / 'models.py', base / 'models.py.temoin'
    if not (current.is_file() and temoin.is_file()):
        return []
    try:
        gen_tree = ast.parse(current.read_text(encoding='utf-8'))
        old_tree = ast.parse(temoin.read_text(encoding='utf-8'))
    except SyntaxError:
        return []                                         # un autre juge (compile) le dit
    gen_classes = {n.name: _class_members(n) for n in gen_tree.body if isinstance(n, ast.ClassDef)}
    still_held = set().union(*gen_classes.values()) if gen_classes else set()
    still_held |= _inherited_members(gen_tree)
    lost = set()
    for n in old_tree.body:
        if isinstance(n, ast.ClassDef) and n.name in gen_classes:
            lost |= _class_members(n) - gen_classes[n.name]
    lost -= still_held
    if not lost:
        return []

    trees = {rel: tree for rel, tree in _package_trees(label).items()
             if rel.name != 'models.py' and not is_test_module(rel.parts)}   # cf. `converge`
    # Attributs posés PAR LEUR NOM sur l'élément (vues générées : `_set_unless_property`).
    for tree in trees.values():
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and len(n.args) >= 2
                    and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)
                    and getattr(n.func, 'id', getattr(n.func, 'attr', '')) in
                    ('setattr', '_set_unless_property')):
                lost.discard(n.args[1].value)
    if not lost:
        return []

    found = []
    for rel, tree in trees.items():
        for n in ast.walk(tree):
            if isinstance(n, ast.Attribute) and n.attr in lost:
                found.append(f'{rel.as_posix()}:{n.lineno} .{n.attr}')
    tag = re.compile(r'\{\{(.*?)\}\}|\{%(.*?)%\}', re.S)
    attr = re.compile(r'\.(' + '|'.join(sorted(map(re.escape, lost))) + r')\b')
    templates = (sorted((base / 'templates').rglob('*.html'))
                 if (base / 'templates').is_dir() else [])
    # Un gabarit COPIÉ que plus rien ne rend (vues et index générés en citent d'autres) n'est
    # pas un lecteur : on ne lit que ceux qu'un fichier VIVANT cite par `<label>/<nom>`.
    living = '\n'.join(p.read_text(encoding='utf-8', errors='replace')
                       for p in [base / rel for rel in trees] + templates)
    for p in templates:
        if f'{label}/{p.name}' not in living:
            continue
        text = p.read_text(encoding='utf-8', errors='replace')
        for m in tag.finditer(text):
            for a in attr.finditer(m.group(1) or m.group(2) or ''):
                line = text.count('\n', 0, m.start()) + 1
                found.append(f'{p.relative_to(base).as_posix()}:{line} .{a.group(1)}')
    return sorted(set(found))


def new_app_key_error(key: str) -> str:
    """'' si `key` peut nommer une app NOUVELLE née d'un manifeste ; sinon la raison du refus.

    La règle de la création de zéro, sortie du corps de `_create_from_manifest` (2026-10-15) pour
    que le rôle `app` de wama-dev-ai refuse AVANT d'appeler un modèle exactement ce que la
    naissance refuserait après : il en tenait une copie qui admettait les chiffres."""
    from wama.common.app_registry import APP_CATALOG
    if not re.fullmatch(r'[a-z_]+', key or ''):
        return f'Clé d\'app invalide : {key!r} (underscore_case, AGENTS.md).'
    if key in APP_CATALOG or (WAMA_DIR / key).exists():
        return (f'{key} existe déjà : on ne crée DE ZÉRO qu\'une app nouvelle '
                f'(pour une app existante : `app_sandbox create {key}`).')
    return ''


def first_pass_targets(manifest: dict) -> list:
    """Les gabarits du PREMIER temps d'une naissance de zéro — ce qui ne dépend que du manifeste.
    Le pipeline (une app à plusieurs process) se lit par la CLÉ, comme au corpus (`pipeline_decl`) :
    `function_specs.py` n'est rendu que s'il est déclaré — sans lui, une app à un process, le cas
    normal ; `surfaces` seulement si le manifeste en déclare."""
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline
    from wama.common.manifests.codegen.surfaces_gen import declared_surfaces
    targets = ['apps', 'models', 'params', 'tasks']
    if declared_pipeline(manifest.get('key') or '')[0]:
        targets.append('function_specs')
    if declared_surfaces(manifest):
        targets.append('surfaces')
    return targets


def first_pass_refusals(manifest: dict) -> list:
    """Les refus des gabarits du premier temps, rendus À BLANC — rien n'est écrit.

    Le juge d'un brouillon, c'est la génération : la validation du kind ne regarde que la forme.
    Vécu le 2026-10-16 : un brouillon du rôle `app` jugé « clean » portait la surface d'édition du
    Writer (`draft_file`, sortie d'aucun process de l'app) ; seule la naissance l'a refusé. Le rôle
    appelle désormais ce rendu avant de rendre son verdict."""
    import importlib
    refusals = []
    for target in first_pass_targets(manifest):
        _, mod_path, fn_name = _SUBSTITUTABLE[target]
        rendered, reason = getattr(importlib.import_module(mod_path), fn_name)(manifest)
        if rendered is None:
            refusals.append(f'Gabarit {target} : rien à générer — {reason}')
    return refusals


def _app_manifest_file(path) -> tuple:
    """`(manifeste, chemin)` d'un manifeste `app` FICHIER, lu et VALIDÉ — la lecture commune de
    la création de zéro et de la substitution d'une app née d'un manifeste (2026-10-12)."""
    import json

    from wama.common.manifests.kinds import MANIFEST_KINDS
    manifest_path = Path(path) if Path(path).is_absolute() else BASE_DIR / path
    try:
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise CommandError(f'Manifeste illisible : {manifest_path} ({exc})')
    if manifest.get('manifest_kind') != 'app':
        raise CommandError("Seul un manifeste de kind `app` crée une app.")
    errors = MANIFEST_KINDS['app'].validate(manifest.get('body') or {})
    if errors:
        raise CommandError('Manifeste invalide : ' + ' ; '.join(errors[:5]))
    return manifest, manifest_path


def _introspected_data(label: str):
    """La facette `data` des modèles de `label`, introspectée dans un SOUS-PROCESSUS — ce qu'on
    lit après avoir RÉÉCRIT son `models.py` dans ce processus-ci, dont le registre des modèles
    garde l'ancienne classe. Le second temps de la création de zéro, et la substitution d'une app
    née d'un manifeste après un `models`. `(data, cause)` : `data` None si l'introspection ne rend
    rien, `cause` la dernière ligne d'erreur du sous-processus."""
    import json
    r = _manage(['shell', '-c',
                 'import json;from wama.common.manifests.builtin.app import _data;'
                 f"print('DATA=' + json.dumps(_data('{label}')))"])
    line = next((ln for ln in (r.stdout or '').splitlines() if ln.startswith('DATA=')), '')
    return (json.loads(line[5:]) if line else None), _last_cause(r.stdout, r.stderr)


def _born_manifest(label: str, entry: dict, fresh: bool = False) -> tuple:
    """`(manifeste, clé)` d'une app NÉE D'UN MANIFESTE : le fichier d'où elle est née, plus la
    facette `data` introspectée de ses modèles — le second temps de `_create_from_manifest`, que
    `views_gen` et `templates_gen` exigent. Ici l'app est installée : l'introspection se fait dans
    le processus — sauf `fresh`, quand ce processus vient de réécrire son `models.py` : il en
    garde l'ancienne classe (2026-12-01 : une chaîne `models,views+templates` du translator rendait
    ses vues avec une colonne retirée), le sous-processus de la création la lit à neuf."""
    from wama.common.manifests.builtin.app import _data
    manifest, _path = _app_manifest_file(entry['from_manifest'])
    data, cause = _introspected_data(label) if fresh else (_data(label), '')
    if not (data or {}).get('models'):
        raise CommandError(f'Introspection des modèles de {label} vide.' + (f' ({cause})' if cause else ''))
    manifest.setdefault('body', {})['data'] = data
    return manifest, manifest.get('key') or ''


#: Les facettes qu'une app NÉE D'UN MANIFESTE garde au registre, pour les accesseurs qui la lisent
#: sans source (`sandbox.born_declaration`) : modes (→ ports dérivés, card d'entrée v4), cibles de
#: prompts (→ pipeline de prompts, fichiers de référence), et depuis le 2026-11-01 triade de
#: l'assistant (`tool_api.triad_spec` → `TRIAD_SPECS`) et nœud du Studio (`studio` →
#: `GENERIC_APPS`), injectées par `sandbox.inject_sandbox_registry(born=…)`.
BORN_DECLARED_FACETS = ('modes', 'prompts', 'tool_api', 'studio')


def born_registry_facts(manifest: dict, label: str) -> dict:
    """Ce que le registre retient d'une app née d'un manifeste : sa fiche de CATALOGUE (calculée
    ici, Django chargé, relue au boot sans rien importer) et ses DÉCLARATIONS. Une seule lecture
    du manifeste pour la naissance ET la régénération (`substitute`) — jusqu'au 2026-11-01 la
    naissance seule les écrivait : une facette ajoutée au manifeste (la triade du Writer) ne
    l'atteignait jamais sans la retirer, données comprises."""
    from wama.common.manifests.builtin.app import (_capabilities_target, _identity_target,
                                                   _ports_target)
    body = manifest.get('body') or {}
    catalog = {**_identity_target(manifest), **_ports_target(manifest),
               **_capabilities_target(manifest)}
    catalog['url_name'] = f"{label}:{(catalog.get('url_name') or 'x:index').split(':', 1)[-1]}"
    return {'catalog': catalog,
            'declarations': {f: body.get(f) for f in BORN_DECLARED_FACETS if body.get(f)}}


def render_payload(manifest: dict, target: str, born: bool) -> dict:
    """Le manifeste que le gabarit de `target` reçoit lors d'une substitution.

    Une app NÉE d'un manifeste rend son modèle comme à sa CRÉATION : le squelette (A5) depuis le
    manifeste, jamais la facette `data` introspectée — qui ne peut rien apprendre du manifeste
    (mesuré le 2026-10-13 : `processing.revisions` ne donnait pas son mixin), perd la glu du modèle
    (`filename`, `__str__`, libellés du lot) et RE-suffixait les related_name
    (`…_writer_01_writer_01`, une migration de plus à chaque passage). L'introspection reste ce
    que les vues et les gabarits exigent (second temps de la création). Une jumelle d'une app
    existante, elle, garde la facette `data` : son modèle EST celui de sa source."""
    if not (born and target == 'models'):
        return manifest
    payload = copy.deepcopy(manifest)
    payload.get('body', {}).pop('data', None)
    return payload


def _dead_copied_templates(label: str) -> list:
    """Gabarits COPIÉS de la jumelle que plus aucun de ses fichiers ne nomme — chemins relatifs
    au paquet, prêts pour `_withdraw_modules`.

    Une substitution `templates` écrit `index.html` et `_generic_card.html` ; les cards COPIÉES
    (`_item_card.html`, `_job_card.html`…) restaient sur disque sans que rien ne les inclue, et
    trompaient toute lecture du code (2026-10-12, relevé par l'instance « aperçu » : un contrat a
    dû apprendre à les écarter). Une card est VIVANTE si un autre fichier du paquet cite son nom
    (`card_template=`, `render`, `{% include %}`, nom calculé : on cherche le NOM DE FICHIER, pas
    le chemin). Un gabarit généré (marque `manifest-gen`) n'est jamais concerné."""
    pkg = WAMA_DIR / label
    tpl_dir = pkg / 'templates' / label
    if not tpl_dir.is_dir():
        return []
    texts = {p: p.read_text(encoding='utf-8', errors='replace')
             for p in pkg.rglob('*') if p.is_file() and p.suffix.lower() in TEXT_EXT
             and not any(part in SKIP_DIRS for part in p.relative_to(pkg).parts)}
    # Ce qui SERT un gabarit : son nom en CHAÎNE (`'x_01/_card.html'`, `f'{app}/_card.html'`,
    # `"_card.html"`) dans un fichier SERVI. Pas une mention en commentaire (« `_job_card.html` »
    # d'un JS copié gardait la card de converter_01 en vie), ni un test COPIÉ, que la suite écarte.
    servers = {p: t for p, t in texts.items()
               if not is_test_module(p.relative_to(pkg).parts)}
    dead = []
    for card in sorted(tpl_dir.glob('*.html')):
        if 'manifest-gen' in texts.get(card, '')[:600]:
            continue
        named = re.compile(r"""[/'"]""" + re.escape(card.name) + r"""['"]""")
        if not any(named.search(text) for other, text in servers.items() if other != card):
            dead.append(card.relative_to(pkg).as_posix())
    return dead


def _withdraw_modules(label: str, files: list) -> list:
    """Retire de la jumelle les modules `files` (copies remplacées), témoin `.temoin`
    préservé une fois — un échec les ramène par `_give_back`, un `revert` depuis leur témoin.
    Rend les retirés."""
    withdrawn = []
    for f in files:
        p = WAMA_DIR / label / f
        if not p.is_file():
            continue
        t = p.with_name(p.name + '.temoin')
        if not t.exists():
            shutil.copy2(p, t)
        p.unlink()
        withdrawn.append(f)
    return withdrawn


def _held_before(paths) -> dict:
    """Ce que portent ces fichiers À L'INSTANT — leurs octets, `None` pour un fichier absent.
    Pris avant qu'une substitution n'écrive ou ne retire quoi que ce soit ; `_give_back` le rend."""
    return {p: (p.read_bytes() if p.is_file() else None) for p in paths}


def _give_back(held: dict) -> None:
    """Rend chaque fichier tel que `_held_before` l'a lu ; un fichier qui n'existait pas est retiré.

    Un échec rendait le fichier à son `.temoin`, la copie du jour de la CRÉATION de la jumelle :
    un fichier généré qui tenait était jeté avec l'essai manqué, et un témoin vieilli (mot-clé
    retiré du commun depuis) laissait la jumelle en erreur d'import — mesuré le 2026-11-28 sur
    quatre jumelles. Le témoin reste la référence du diff et la destination d'un `revert` demandé."""
    for path, content in held.items():
        if content is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(content)


def _detach_in_two_steps(label: str, written) -> list:
    """Réécrit les migrations que `makemigrations` vient de créer (`column_retirement.in_two_steps`) ; rend
    les champs retirés."""
    from django.db import connection
    from wama.common.utils.column_retirement import in_two_steps

    def has_column(model, name):
        with connection.cursor() as cursor:
            table = f'{label}_{model}'
            if table not in connection.introspection.table_names(cursor):
                return False
            columns = {c.name for c in connection.introspection.get_table_description(cursor, table)}
        return bool({name, f'{name}_id'} & columns)
    retired = []
    for path in written:
        source = path.read_text(encoding='utf-8')
        rewritten, names = in_two_steps(source, has_column)
        if rewritten != source:
            path.write_text(rewritten, encoding='utf-8')
        retired += names
    return retired


def _last_cause(stdout: str, stderr: str, width: int = 200) -> str:
    """La CAUSE d'un sous-process en échec : sa dernière ligne utile, avertissements de
    bibliothèques écartés — jamais les premiers caractères du flux."""
    lines = [l.strip() for l in ((stdout or '') + '\n' + (stderr or '')).splitlines()
             if l.strip() and 'Warning' not in l and 'import pynvml' not in l]
    return (lines[-1] if lines else '')[-width:]


def _save_entry(entry: dict) -> None:
    """Réécrit le registre en ne portant que L'ENTRÉE de cette jumelle, relue à l'instant.

    Une substitution dure plusieurs minutes (check + smokes en sous-process) et tenait la
    liste ENTIÈRE chargée à son début : deux chaînes lancées en parallèle sur deux jumelles
    se sont écrasées (2026-09-22 — le `views: ok` de `describer_01` remplacé par la copie
    périmée que la chaîne `composer_01` avait relue avant lui ; disque généré, registre
    « revert »). Le registre est partagé par le DÉPÔT, pas par la chaîne : on n'y écrit que
    ce qu'on a mesuré.
    """
    current = load_registry()
    label = entry.get('label')
    if any(e.get('label') == label for e in current):
        out = [entry if e.get('label') == label else e for e in current]
    else:
        out = current + [entry]
    save_registry(out)


def _drop_entry(label: str) -> None:
    """Retire L'ENTRÉE `label` du registre RELU à l'instant — le pendant de `_save_entry`.

    `remove` chargeait la liste à son début, passait des minutes dans `migrate zero`, puis la
    réécrivait entière : les jumelles créées entre-temps par une autre chaîne disparaissaient
    du registre, paquet et tables restant sur disque (2026-10-07 : `anonymizer_01` et
    `reader_01`, effacées par le retrait concurrent de `describer_01`).
    """
    save_registry([e for e in load_registry() if e.get('label') != label])


def _manage(args: list, env: dict = None) -> subprocess.CompletedProcess:
    """manage.py en SOUS-PROCESS FRAIS : le boot relit sandbox_apps.json — le process
    courant, lui, ne connaît pas (encore/plus) la jumelle (même principe que app_regen_check).
    `env` : variables AJOUTÉES à l'environnement du sous-process (la base de test, au retrait)."""
    return subprocess.run([sys.executable, str(BASE_DIR / 'manage.py'), *args],
                          capture_output=True, text=True, cwd=str(BASE_DIR),
                          env={**os.environ, **env} if env else None)


def _test_database_name() -> str:
    """Le nom de la base de TEST (celle que `manage.py test --keepdb` conserve d'un run à l'autre)
    — celui que Django calcule lui-même (`TEST.NAME`, sinon `test_<NAME>`)."""
    from django.db import connection
    return connection.creation._get_test_db_name()


def _twin_leftovers(conn, label: str) -> tuple:
    """Ce que la base de `conn` porte encore d'une jumelle : ses tables (`<label>_…`) et ses
    migrations enregistrées. Lu par le curseur de CETTE connexion — `MigrationRecorder` interroge
    par alias, et sur une connexion à part il lirait la base réelle."""
    from django.db.migrations.recorder import MigrationRecorder
    recorder_table = MigrationRecorder.Migration._meta.db_table
    with conn.cursor() as cursor:
        names = conn.introspection.table_names(cursor)
        recorded = []
        if recorder_table in names:
            cursor.execute(f'SELECT name FROM {conn.ops.quote_name(recorder_table)} WHERE app = %s '
                           'ORDER BY name', [label])
            recorded = [row[0] for row in cursor.fetchall()]
    return sorted(n for n in names if n.startswith(f'{label}_')), recorded


def _test_database_leftovers(label: str):
    """`_twin_leftovers` sur la base de TEST, par une connexion À PART (la forme de
    `BaseDatabaseWrapper._nodb_cursor` : le même réglage, une autre base). `None` quand elle
    n'existe pas ou ne se laisse pas joindre — il n'y a alors rien à y retirer."""
    from django.db import DEFAULT_DB_ALIAS, DatabaseError, connections
    # La connexion RÉELLE du processus, pas `django.db.connection`, qui n'en est que le relais :
    # c'est sa classe qu'on instancie sur l'autre base.
    current = connections[DEFAULT_DB_ALIAS]
    probe = type(current)({**current.settings_dict, 'NAME': _test_database_name()},
                          alias='twin_test_database')
    try:
        return _twin_leftovers(probe, label)
    except DatabaseError:
        return None
    finally:
        probe.close()


def replace_glue_hole(source: str, function: str, code: str) -> str:
    """`source` où la fonction `function` — encore un TROU DE GLU — est remplacée par `code`.
    Lève `ValueError` si la fonction est absente, si elle n'est plus un trou (on n'écrase JAMAIS
    une glu écrite), ou si le résultat ne compile pas. Pure : aucun fichier touché."""
    import ast
    target = next((n for n in ast.parse(source).body
                   if isinstance(n, ast.FunctionDef) and n.name == function), None)
    if target is None:
        raise ValueError(f'{function} absente du fichier.')
    lines = source.splitlines(keepends=True)
    if 'TROU DE GLU' not in ''.join(lines[target.lineno - 1:target.end_lineno]):
        raise ValueError(f"{function} n'est plus un trou de glu : rien n'est écrasé.")
    new_source = (''.join(lines[:target.lineno - 1]) + code.rstrip('\n') + '\n'
                  + ''.join(lines[target.end_lineno:]))
    try:
        compile(new_source, 'tasks.py', 'exec')
    except SyntaxError as exc:
        raise ValueError(f'Le fichier résultant ne compile pas : {exc}')
    return new_source


def glue_plan(data: dict, label: str = '') -> dict:
    """Ce que `app_sandbox glue` ferait de la sortie `data` du rôle `codegen`, SANS rien écrire —
    les gardes mêmes de la commande (`_apply_glue` les lit ici), et ce qu'elle écrirait en clair.

    Rend `{applicable, reason, app, function, title, summary}` (+ `source` et `path`, le fichier
    résultant, quand elle s'applique). Lu par la supervision (`dev_tools.ROLES[…]['explains']`) :
    « Sortie de rôle à appliquer » ne disait ni ce que la commande change ni si elle le peut encore
    (2026-12-03 : deux sorties d'août écrites pour des apps RÉELLES, que la commande refuse,
    attendaient depuis quatre mois)."""
    label = label or str(data.get('app') or '')
    function, task, process = (data.get(k) or '' for k in ('function', 'task', 'process'))
    plan = {'applicable': False, 'reason': '', 'app': label, 'function': function,
            'title': '', 'summary': ''}

    def refuse(reason: str) -> dict:
        plan['reason'] = reason
        return plan

    if not next((e for e in load_registry() if e.get('label') == label), None):
        return refuse(f"{label} n'est pas une app du bac à sable.")
    if data.get('role') != 'codegen':
        return refuse("Sortie qui n'est pas celle du rôle codegen.")
    # APPLIED est admis : RÉ-appliquer une glu déjà validée sur une app RÉGÉNÉRÉE (ses trous
    # sont revenus) ne redemande pas la décision — elle a eu lieu ; chaque application est tracée.
    if data.get('status') not in ('PENDING_HUMAN_VALIDATION', 'APPLIED'):
        return refuse(f"Sortie {data.get('status')} : elle ne s'applique pas.")
    if data.get('app') != label:
        return refuse(f"Glu écrite pour {data.get('app')}, pas pour {label}.")
    code = _rename_text(data.get('code') or '', LABEL_RE.match(label).group('base'), label)
    path = WAMA_DIR / label / 'tasks.py'
    try:
        source = replace_glue_hole(path.read_text(encoding='utf-8'), function, code)
    except (OSError, ValueError) as exc:
        return refuse(str(exc))
    warnings = (data.get('checks') or {}).get('warnings') or []
    plan.update(
        applicable=True, source=source, path=path,
        title=(f"Glu de la tâche `{task}`" + (f" (process {process})" if process else '')
               + f" — app du bac à sable « {label} »"),
        summary=(f"remplace le corps provisoire (« trou de glu ») de `{function}` dans "
                 f"wama/{label}/tasks.py par le code que le rôle a écrit"
                 + (f" ({data['model']})" if data.get('model') else '')
                 + " ; aucune app réelle n'est touchée, une glu déjà écrite n'est jamais écrasée"
                 + (f" ; le contrôle a relevé {len(warnings)} avertissement(s), dont : {warnings[0]}"
                    if warnings else '')
                 + " ; relancer les workers ensuite"))
    return plan


def apply_glue(label: str, data: dict, out_file: Path, applied_by: str = '') -> dict:
    """ÉCRIT la glu de la sortie `data` dans `wama/<label>/tasks.py` et marque la sortie `APPLIED`
    (qui, quand, où) — les gardes de `glue_plan`, relues à l'instant. LÈVE `ValueError` avec la
    raison quand elle ne s'applique pas. UN corps pour la commande (`app_sandbox glue`) et pour le
    bouton « Appliquer » de la supervision (`decide_glue`)."""
    import json
    plan = glue_plan(data, label)
    if not plan['applicable']:
        raise ValueError(plan['reason'])
    plan['path'].write_text(plan['source'], encoding='utf-8')
    now = datetime.now(timezone.utc).isoformat(timespec='seconds')
    data.setdefault('applications', []).append({'by': applied_by or None, 'at': now})
    data.update(status='APPLIED', applied_by=applied_by or None, applied_at=now,
                written=f"wama/{label}/tasks.py::{plan['function']}")
    out_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    # Qui applique la glu prend part à l'app : il rejoint ses développeurs (2026-11-02) — ici,
    # pour la commande ET pour le bouton (la commande seule le faisait).
    if applied_by:
        from django.contrib.auth import get_user_model

        from wama.accounts.app_access import record_participation
        account = get_user_model().objects.filter(username=applied_by).first()
        if account is not None:
            record_participation(account, label)
    return {'function': plan['function'], 'written': data['written'], 'model': data.get('model')}


def decide_glue(user, name: str, accept: bool) -> dict:
    """Le geste de la supervision sur une glu proposée (`dev_tools.ROLES['codegen']['decides']`) :
    APPLIQUER (`apply_glue`) ou REFUSER (la sortie passe `REJECTED`) — `{done, reason?, written?,
    note?}`. Décision de Fabien, 2026-12-03 : une glu du bac à sable s'applique d'un bouton, après
    inspection ; elle n'écrit que dans une app du BAC À SABLE, jamais dans une app réelle, et
    jamais par-dessus une glu déjà écrite. Qui : un administrateur, un auteur de cette app, ou qui la
    reçoit en collaboration (`accounts.app_access.can_develop`, la règle de `dev_sandbox`)."""
    import json

    from wama.accounts.app_access import can_develop
    from wama.accounts.permissions import is_admin_tier
    from wama.common.services.backend_proposals import outputs_dir
    out_file = outputs_dir() / Path(str(name)).name          # jamais un chemin hors d'outputs/
    if not out_file.is_file():
        return {'done': False, 'reason': f'sortie introuvable : {name}'}
    data = json.loads(out_file.read_text(encoding='utf-8'))
    label = str(data.get('app') or '')
    if not (is_admin_tier(user) or can_develop(user, label)):
        return {'done': False, 'reason': f"« {label} » : seuls ses auteurs, ses collaborateurs et les "
                                         "administrateurs appliquent une glu"}
    who = getattr(user, 'username', '') or ''
    if not accept:
        if data.get('status') != 'PENDING_HUMAN_VALIDATION':
            return {'done': False, 'reason': f"sortie {data.get('status')} : rien à refuser"}
        data.update(status='REJECTED', rejected_by=who or None)
        out_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        return {'done': True}
    try:
        done = apply_glue(label, data, out_file, applied_by=who)
    except (OSError, ValueError) as exc:
        return {'done': False, 'reason': str(exc)}
    return {'done': True, 'written': done['written'],
            'note': "relancer les workers pour qu'ils chargent la glu appliquée"}


def tell_version_born(src: str, label: str, owner: str) -> None:
    """La version de `owner` est née : lui, l'auteur de l'app et les administrateurs (elle attend leur relance du
    service pour s'ouvrir) l'apprennent dans WAMA."""
    from django.contrib.auth import get_user_model

    from wama.accounts.app_access import app_title, developers_of
    from wama.accounts.permissions import administrators
    from wama.common.utils.notifications import notify_in_app
    person = get_user_model().objects.filter(username=owner).first()
    if person is None:
        return
    title = app_title(src)
    notify_in_app([person], 'app_version', f'Votre version de « {title} » est prête',
                  body=f"Elle s'appelle {label} et s'ouvrira à la prochaine relance de WAMA par un administrateur. L'app "
                       "d'origine n'a pas bougé.", app=src)
    others = {u.pk: u for u in [*developers_of(src), *administrators(like=person)] if u.pk != person.pk}
    notify_in_app(list(others.values()), 'app_version', f'{owner} a sa version de « {title} »',
                  body=f"Elle s'appelle {label}. L'app d'origine n'a pas bougé. Il faut relancer WAMA pour qu'elle s'ouvre.",
                  app=src)


#: Le JUGE d'un paquet, en UN sous-processus frais (le boot relit le registre) : `check`, la page,
#: puis la file habitée. Chaque étape s'annonce (`JUDGE-STAGE`) avant de jouer, pour que l'appelant
#: sache laquelle a échoué. Codes : 0 tout tient ; 3 `check` KO ; 1 la page ou un rendu de card
#: lève ou n'est pas 200 ; 2 témoin INCRÉABLE (contraintes propres à l'app — non mesuré, jamais
#: bloquant).
_JUDGE_SCRIPT = r'''
import os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()
label, item_model, check_card, run_check = sys.argv[1], sys.argv[2], sys.argv[3] == '1', sys.argv[4] == '1'
if run_check:
    print('JUDGE-STAGE check', flush=True)
    from django.core.management import call_command
    try:
        call_command('check')
    except Exception as exc:
        print(exc)
        raise SystemExit(3)
from django.test import Client
print('JUDGE-STAGE page', flush=True)
r = Client().get(f'/{label}/', follow=True)
print(r.status_code)
if r.status_code != 200:
    # La CAUSE en dernière ligne (c'est elle que le verdict cite) : où la page a fini, et ce
    # qu'elle répond — un « 404 » seul ne dit ni la route ni la vue (avatarizer_01, 20/10).
    import re as _re
    html = _re.sub(r'(?is)<(style|script)\b.*?</\1>', ' ', r.content.decode('utf-8', 'replace'))
    body = _re.sub(r'\s+', ' ', _re.sub(r'<[^>]+>', ' ', html)).strip()
    # La page d'erreur de Django dit la cause après « Raised by » / « didn't match » : citer de là.
    found = _re.search(r'(Raised by|didn.t match|Page not found|Exception Value)', body)
    hops = ' -> '.join(u for u, _ in r.redirect_chain) or f'/{label}/'
    cause = body[found.start() if found else 0:][:240]
    if r.status_code == 404:
        # Une jumelle dont le module d'URL LÈVE à l'import est écartée EN SILENCE par l'injection
        # (`sandbox`) : la page n'existe pas, et `check` ne voit rien. Le dire (transcriber_01, 20/10).
        try:
            import importlib
            importlib.import_module(f'wama.{label}.urls')
        except Exception as exc:
            cause = f'wama.{label}.urls lève à l\'import : {type(exc).__name__}: {exc}'[:300]
    print(f'{r.status_code} sur {hops} : {cause}')
    raise SystemExit(1)
if not item_model:
    raise SystemExit(0)
# Smoke « file HABITÉE » : un élément témoin créé, la page rendue (et la card seule si
# `check_card`), le témoin supprimé.
print('JUDGE-STAGE populated', flush=True)
from django.apps import apps
from wama.common.services.nightly_tests import get_test_dev_user
M = apps.get_model(label, item_model)
u = get_test_dev_user()
try:
    it = M.objects.create(user=u)
except Exception as e:
    print('temoin increable:', e)
    raise SystemExit(2)
try:
    c = Client()
    c.force_login(u)
    r = c.get(f'/{label}/', follow=True)
    print(r.status_code)
    # La card SEULE aussi (`card_html`) : des vues GÉNÉRÉES rendent le partial généré
    # `_generic_card.html`, que des templates COPIÉS n'ont pas — page 200, mais 🗑/⚙/↻ (qui
    # redemandent la card) en 500. Mesuré sur composer_01 le 2026-09-22 par le contrat générique
    # de suppression, invisible du smoke de page. Route absente (app sans card_html) → non
    # mesuré, jamais bloquant.
    if check_card:
        from django.urls import reverse, NoReverseMatch
        try:
            url = reverse(f'{label}:card_html', args=[it.id])
        except NoReverseMatch:
            url = None
        if url:
            r2 = c.get(url)
            print('card_html', r2.status_code)
            r = r2 if r2.status_code != 200 else r
finally:
    it.delete()
raise SystemExit(0 if r.status_code == 200 else 1)
'''


def _judge(label: str, item_model: str = '', check_card: bool = False,
           run_check: bool = False) -> subprocess.CompletedProcess:
    """`check` (si `run_check`), la page de la jumelle, puis sa file HABITÉE (si `item_model`) —
    en UN sous-processus (2026-10-20). C'étaient trois processus, chacun avec son démarrage de
    Django et son chargement de toute la configuration d'URL (≈ 60 s sous WSL, mesuré) : une
    substitution en payait trois, une jumelle une vingtaine. Codes : voir `_JUDGE_SCRIPT`."""
    return subprocess.run(
        [sys.executable, '-c', _JUDGE_SCRIPT, label, item_model or '', '1' if check_card else '0',
         '1' if run_check else '0'],
        capture_output=True, text=True, cwd=str(BASE_DIR))


def _judge_stage(result: subprocess.CompletedProcess) -> str:
    """L'étape où le juge s'est arrêté (`check`, `page`, `populated`) — la dernière annoncée."""
    stages = re.findall(r'^JUDGE-STAGE (\w+)$', result.stdout or '', re.M)
    return stages[-1] if stages else 'boot'


class Command(BaseCommand):
    help = "Bac à sable d'apps : create <app> / remove <app_NN> / list (route §10.3 marche S)"
    # PAS de check système au démarrage : une jumelle CASSÉE (enregistrée, modèle refusé)
    # bloquait la commande entière — `remove` compris, donc plus aucun moyen de la retirer (vécu le
    # 2026-09-30 sur la 1ʳᵉ app de zéro). Les juges de la commande lancent leur propre
    # `manage.py check` en sous-processus, là où il mesure quelque chose.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument('action', choices=['create', 'fork', 'remove', 'list', 'substitute', 'revert',
                                               'glue', 'converge'])
        parser.add_argument('app', nargs='?', help='app source (create) ou label jumeau (remove/substitute)')
        # Options et arguments en ANGLAIS (AGENTS.md, décision du 2026-09-14 : une option de ligne
        # de commande est du code). Renommés le 2026-10-01 : `cible` → `target`, `--proprietaire`
        # → `--owner` (relevé par Fabien sur la page du Writer).
        parser.add_argument('target', nargs='?',
                            help=f"substitute/revert : {sorted(_SUBSTITUTABLE)} — fichier à passer "
                                 "en GÉNÉRÉ ; substitute static : recopier le static/ de la "
                                 "source ; substitute tests : recopier ses tests (l'oracle de "
                                 f"convergence) ; substitute {' | '.join(COPIED_GLUE)} : recopier "
                                 "sa glu copiée (utils/, backends/, scénarios nocturnes, "
                                 "commandes de gestion) ; "
                                 "glue : sortie du rôle codegen à appliquer")
        parser.add_argument('--from-manifest', default='',
                            help="create : crée l'app DE ZÉRO depuis un manifeste `app` FICHIER "
                                 "(ex. manifests/app_drafts/writer.json) — sans app source "
                                 "(route « app de zéro », WAMA_APP_GENERATION_ROUTE §10.5)")
        parser.add_argument('--owner', default='',
                            help="create : username du développeur CRÉATEUR (le bac à sable est "
                                 "aux développeurs et administrateurs ; par les outils de "
                                 "l'assistant, un développeur n'atteint que les siennes — "
                                 "2026-11-02) ; vide = app d'opérateur, administrateurs seuls "
                                 "par les outils ; glue : qui applique")

    def handle(self, *args, **opts):
        action = opts['action']
        if action == 'list':
            entries = load_registry()
            if not entries:
                self.stdout.write('Aucune jumelle (registre vide ou absent : '
                                  f'{REGISTRY_PATH}).')
            for e in entries:
                subs = ', '.join(f"{k}:{v.get('verdict')}" for k, v in
                                 (e.get('substituted') or {}).items()) or '—'
                self.stdout.write(f"  {e['label']}  ← {e.get('generated_from')}  "
                                  f"({e.get('created', '?')})  substitués : {subs}")
            return

        if action == 'create' and opts.get('from_manifest'):
            self._create_from_manifest(opts['from_manifest'],
                                       owner=opts.get('owner') or '')
            return

        app = opts.get('app')
        if not app:
            raise CommandError(f"app_sandbox {action} exige un nom d'app.")

        if action == 'glue':
            self._apply_glue(app, opts.get('target'), applied_by=opts.get('owner') or '')
        elif action == 'create':
            self._create(app, owner=opts.get('owner') or '')
        elif action == 'fork':
            self._fork(app, opts.get('owner') or '', opts.get('target') or '')
        elif action == 'substitute' and ',' in (opts.get('target') or ''):
            self._substitute_chain(app, opts['target'])
        elif action == 'substitute' and opts.get('target') == 'tests':
            self._resync_tests(app)
        elif action == 'substitute' and opts.get('target') == 'static':
            self._resync_static(app)
        elif action == 'substitute' and opts.get('target') in COPIED_GLUE:
            self._resync_copied(app, opts['target'])
        elif action == 'substitute':
            self._substitute(app, opts.get('target'))
        elif action == 'revert':
            self._revert(app, opts.get('target'))
        elif action == 'converge':
            self._converge(app)
        else:
            self._remove(app)

    # ── create ───────────────────────────────────────────────────────────────
    def _create(self, src: str, owner: str = ''):
        from wama.common.app_registry import APP_CATALOG
        if src not in APP_CATALOG:
            raise CommandError(f"App inconnue au catalogue : {src}")
        if (APP_CATALOG[src] or {}).get('sandbox'):
            raise CommandError("On ne clone pas une jumelle : la VERSION d'une personne naît par `fork`.")
        if not (WAMA_DIR / src / 'apps.py').exists():
            raise CommandError(f'Package wama/{src} introuvable.')

        label = _next_label(src)
        self.stdout.write(f'Jumelle TÉMOIN : wama/{src} → wama/{label}')
        written = _copy_package(src, label)
        self.stdout.write(f'  {len(written)} fichiers copiés/renommés.')

        _save_entry({'label': label, 'generated_from': src,
                     'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                     'created_by': owner,
                     'stage': 'S1-temoin'})
        if not self._fresh_tables(label):
            return
        self.stdout.write(self.style.SUCCESS(
            f'Jumelle {label} prête : /{label}/ (dev-only). '
            '⚠ Redémarrer gunicorn/workers pour la servir.'))

    def _fresh_tables(self, label: str) -> bool:
        """Les migrations FRAÎCHES d'une app copiée, en sous-process (boot avec l'app enregistrée)."""
        for step in (['makemigrations', label], ['migrate', label]):
            r = _manage(step)
            tail = (r.stdout or r.stderr).strip().splitlines()[-3:]
            self.stdout.write(f"  manage.py {' '.join(step)} → rc={r.returncode}")
            for line in tail:
                self.stdout.write(f'    {line}')
            if r.returncode != 0:
                self.stderr.write(self.style.ERROR(
                    '  ÉCHEC — la jumelle reste enregistrée pour diagnostic ; '
                    f'`app_sandbox remove {label}` pour tout retirer.'))
                return False
        return True

    # ── fork : la VERSION d'une personne (partage en modification, 2026-12-30) ────────────────
    def _fork(self, src: str, owner: str, target: str = ''):
        """La version de `owner` de l'app `src` qu'on lui partage en MODIFICATION (décision de Fabien, 2026-12-30 : « il
        peut modifier l'app sous sa propre version ») : le code de l'app tel qu'il est, au bac à sable, avec ses propres
        tables, vides. Une par personne et par app ; l'originale n'est jamais touchée. `target` : la partie à
        régénérer aussitôt SUR CETTE VERSION (la modification qui l'a fait naître)."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.sandbox import own_version_entry, version_of
        if not owner:
            raise CommandError('fork exige --owner : la version appartient à une personne.')
        if src not in APP_CATALOG or not (WAMA_DIR / src / 'apps.py').exists():
            raise CommandError(f'App inconnue, ou sans paquet dans wama/ : {src}')
        label = version_of(owner, src)
        if label:
            self.stdout.write(f'{owner} a déjà sa version de {src} : {label}')
        else:
            label = _next_label(manifest_key(src) or src)        # `describer` → describer_02, `writer_01` → writer_02
            self.stdout.write(f'Version de {owner} : wama/{src} → wama/{label}')
            written = _copy_package(src, label)
            self.stdout.write(f'  {len(written)} fichiers copiés/renommés.')
            entry = own_version_entry(src, label, owner, rename=lambda text: _rename_text(text, src, label))
            _save_entry(entry)
            if not self._fresh_tables(label):
                raise CommandError(f'la version {label} n\'a pas ses tables')
            judged = _judge(label, run_check=True)
            if judged.returncode not in (0, 2):
                entry['failure'] = _last_cause(judged.stdout, judged.stderr)
                _save_entry(entry)
                raise CommandError(f"la version {label} ne tient pas ({entry['failure']}) — elle reste enregistrée ; "
                                   f'`app_sandbox remove {label}` pour la retirer.')
            tell_version_born(src, label, owner)
            self.stdout.write(self.style.SUCCESS(
                f'Version {label} prête : /{label}/. ⚠ Redémarrer gunicorn/workers pour la servir.'))
        if target:
            r = _manage(['app_sandbox', 'substitute', label, target])
            self.stdout.write((r.stdout or '') + (r.stderr or ''))
            if r.returncode != 0:
                raise CommandError(f'{label} : {target} non régénéré ({_last_cause(r.stdout, r.stderr)})')

    # ── create DE ZÉRO depuis un manifeste fichier (route §10.5) ──────────────
    def _create_from_manifest(self, path: str, owner: str = ''):
        """Crée une app DE ZÉRO, sans app source : tout le code vient des gabarits appliqués au
        manifeste. Deux temps, parce que les vues se génèrent depuis les MODÈLES :
          1. apps / models / params / tasks → makemigrations + migrate ;
          2. les modèles ainsi créés sont INTROSPECTÉS (`_data`, le même extracteur que pour
             une app existante) → la facette `data` que `views_gen` exige → urls / views /
             templates, puis check et smokes.
        L'app naît dans le BAC À SABLE (dev seulement) sous le label `<clé>_NN` ; ce qui reste
        à écrire est marqué `TROU DE GLU` — le terrain du rôle `codegen`, jamais rempli ici.
        Un échec laisse l'app enregistrée pour diagnostic (`app_sandbox remove <label>`)."""
        import importlib
        import json

        manifest, manifest_path = _app_manifest_file(path)
        key = manifest.get('key') or ''
        error = new_app_key_error(key)
        if error:
            raise CommandError(error)

        label = _next_label(key)
        pkg = WAMA_DIR / label
        self.stdout.write(f'App DE ZÉRO : {manifest_path.name} → wama/{label}')

        def render(targets, payload):
            """Rend les cibles ; un refus arrête tout AVANT d'écrire."""
            out = []
            for c in targets:
                fname_c, mod_path, fn_name = _SUBSTITUTABLE[c]
                rendered, raison = getattr(importlib.import_module(mod_path), fn_name)(payload)
                if rendered is None:
                    raise CommandError(f'Gabarit {c} : rien à générer — {raison}')
                out.append((c, fname_c, rendered))
            return out

        holes = {}

        def write(rendered_list):
            for c, fname_c, rendered in rendered_list:
                files = rendered if isinstance(rendered, dict) else {fname_c: rendered}
                for name, content in files.items():
                    text = _rename_text(content, key, label)
                    if c == 'models':
                        text = _patch_related_names(text, label)
                    dest = (pkg / 'templates' / label / name if isinstance(rendered, dict)
                            else pkg / name)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(text, encoding='utf-8')
                    holes[str(dest.relative_to(pkg))] = text.count('TROU DE GLU')
                    self.stdout.write(f'  {dest.relative_to(pkg)} ← GÉNÉRÉ '
                                      f'({len(text.splitlines())} lignes, '
                                      f'{holes[str(dest.relative_to(pkg))]} trou(s) de glu)')

        # 1. Premier temps : ce qui ne dépend que du manifeste (`first_pass_targets`).
        first = render(first_pass_targets(manifest), manifest)
        (pkg / 'migrations').mkdir(parents=True, exist_ok=True)
        (pkg / '__init__.py').write_text('', encoding='utf-8')
        (pkg / 'migrations' / '__init__.py').write_text('', encoding='utf-8')
        write(first)

        # La fiche de catalogue et les déclarations, STOCKÉES au registre (`born_registry_facts`) :
        # `inject_sandbox_catalog` et les accesseurs les relisent au boot sans rien importer.
        try:
            rel_manifest = manifest_path.relative_to(BASE_DIR).as_posix()
        except ValueError:
            rel_manifest = str(manifest_path)
        entry = {'label': label, 'generated_from': '', 'from_manifest': rel_manifest,
                 **born_registry_facts(manifest, label),
                 'created': datetime.now(timezone.utc).isoformat(timespec='seconds'),
                 'created_by': owner, 'stage': 'S0-de-zero'}
        _save_entry(entry)

        def fail(message):
            entry['stage'] = 'S0-de-zero-echec'
            entry['failure'] = message
            _save_entry(entry)
            self.stderr.write(self.style.ERROR(
                f'  ÉCHEC — {message}. L\'app reste enregistrée pour diagnostic ; '
                f'`app_sandbox remove {label}` pour tout retirer.'))

        for step in (['makemigrations', label], ['migrate', label]):
            r = _manage(step)
            self.stdout.write(f"  manage.py {' '.join(step)} → rc={r.returncode}")
            if r.returncode != 0:
                return fail(f"{' '.join(step)} : {_last_cause(r.stdout, r.stderr)}")

        # 2. Deuxième temps : introspection des modèles créés → facette `data` → vues.
        data, cause = _introspected_data(label)
        if not (data or {}).get('models'):
            return fail(f'introspection des modèles de {label} vide ({cause})')
        second_manifest = json.loads(json.dumps(manifest))
        second_manifest['body']['data'] = data
        try:
            second = render(['urls', 'views', 'templates', 'base'], second_manifest)
        except CommandError as exc:
            return fail(str(exc))
        write(second)

        # 3. Juges : cohérence de paquet, check, page, file habitée (+ card seule).
        unresolved = _imports_intra_paquet_non_resolus(label)
        if unresolved:
            return fail('symboles intra-paquet NON RÉSOLUS : ' + ' ; '.join(unresolved[:4]))
        item_model = ((manifest.get('body') or {}).get('processing') or {}).get('item_model')
        judged = _judge(label, item_model or '', check_card=True, run_check=True)
        cause, stage = _last_cause(judged.stdout, judged.stderr), _judge_stage(judged)
        if judged.returncode not in (0, 2):
            if stage in ('boot', 'check'):
                return fail(f'manage.py check KO ({cause})')
            if stage == 'page':
                return fail(f'smoke /{label}/ KO ({cause})')
            return fail(f'smoke file HABITÉE KO — le rendu de card lève ({cause})')
        details = []
        if judged.returncode == 2:
            details.append('file habitée NON MESURÉE (témoin incréable)')

        entry['stage'] = 'S2-de-zero'
        entry['glue_holes'] = holes
        _save_entry(entry)
        total = sum(holes.values())
        self.stdout.write(self.style.SUCCESS(
            f'App {label} créée DE ZÉRO : /{label}/ (dev-only) — {total} trou(s) de glu à '
            f'confier au rôle codegen{" ; " + " ; ".join(details) if details else ""}. '
            '⚠ Redémarrer gunicorn/workers pour la servir.'))
        self._ask_for_what_it_requires(label, manifest, owner)

    def _ask_for_what_it_requires(self, label: str, manifest: dict, owner: str):
        """L'app née HÉRITE de la route de ses modèles et de ses librairies (2026-12-04) : pour le
        compte qui l'a demandée, ce qu'elle requiert et que rien en place ne sert s'installe, et sa
        route est menée. Sans demandeur
        (un essai de génération), rien ne part : ce qui manque est dit. Jamais un échec de naissance."""
        from django.contrib.auth import get_user_model

        from wama.model_manager.services.model_installer import (install_requirements,
                                                                 requirements_left,
                                                                 requirements_said)
        user = get_user_model().objects.filter(username=owner).first() if owner else None
        try:
            lines = (requirements_said(install_requirements(label, apply=True, manifest=manifest,
                                                            user=user)) if user is not None
                     else [f"{left['kind']} {left['key']} : {left['next_step']}"
                           for left in requirements_left(manifest)])
        except Exception as exc:
            lines = [f'ce que {label} requiert ne se lit pas : {type(exc).__name__}: {exc}']
        for text in lines:
            self.stdout.write(self.style.WARNING(f'  ⏳ {text}'))

    # ── glue : APPLIQUER une glu validée (sortie du rôle `codegen`) ────────────
    def _apply_glue(self, label: str, output_path: str, applied_by: str = ''):
        """Remplace le TROU DE GLU d'une fonction de `tasks.py` d'une app du BAC À SABLE par la
        glu qu'un rôle `codegen` a proposée (`wama-dev-ai/outputs/codegen_*.json`).

        Le geste « Valider → appliquer » existait pour les modèles et les backends
        (`backend_proposals.apply`), pas pour une glu d'app : la chaîne « app de zéro » s'arrêtait
        à une sortie qu'il fallait coller à la main (2026-10-01). Gardes : app du bac à sable
        SEULEMENT (jamais une app réelle) ; sortie encore `PENDING_HUMAN_VALIDATION` ; fonction
        visée encore marquée TROU DE GLU (jamais écraser une glu déjà écrite) ; mêmes renommages
        que la génération (`<clé>` → `<label>`) ; le fichier résultant doit COMPILER. La sortie
        passe `APPLIED` (qui, quand, où) — convention de `backend_proposals`.
        Appliquer est une DÉCISION HUMAINE : la commande la sert, elle ne la prend pas."""
        import json

        if not next((e for e in load_registry() if e.get('label') == label), None):
            raise CommandError(f'{label} n\'est pas une app du bac à sable.')
        if not output_path:
            raise CommandError('app_sandbox glue <label> <sortie codegen .json>')
        out_file = Path(output_path) if Path(output_path).is_absolute() else BASE_DIR / output_path
        data = json.loads(out_file.read_text(encoding='utf-8'))
        # Les gardes et l'écriture : UN corps, celui du bouton de la supervision (`apply_glue`).
        try:
            function = apply_glue(label, data, out_file, applied_by=applied_by)['function']
        except ValueError as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS(
            f'{function} ← glu {data.get("model")} appliquée dans wama/{label}/tasks.py. '
            '⚠ Redémarrer les workers pour qu\'ils la chargent.'))

    # ── substitute en CHAÎNE (2026-10-20) ─────────────────────────────────────
    def _substitute_chain(self, label: str, chain: str):
        """`substitute <jumelle> apps,urls+views+templates,tasks+function_specs,…` : chaque groupe
        (séparé par une virgule) est UNE substitution, jouée dans CE processus — le manifeste n'est
        extrait à froid qu'une fois (≈ 87 s sous WSL la première, 0,4 s ensuite) et la commande ne
        redémarre pas Django entre deux cibles. Un groupe qui n'a rien à générer (`surfaces` d'une
        app sans page d'édition) est dit et passé.

        Seconde passe : un groupe revenu au témoin est rejoué une fois si un groupe placé APRÈS lui
        a tenu — les fichiers copiés se citent entre eux (le `function_specs` copié importe une
        fonction privée des tâches, les tâches copiées importent les vues…), et c'est la
        substitution d'un voisin qui les débloque. Mesuré sur la flotte du 20/10."""
        groups = [g.strip() for g in chain.split(',') if g.strip()]
        verdicts = {}

        def play(group):
            """Verdict d'un groupe. Une cible qui n'a RIEN à générer (`function_specs` d'une app
            sans pipeline, `tasks` d'une app sans tâche déclarée) sort du groupe, et le reste se
            joue : sans quoi elle en privait ses voisines (mesuré le 20/10 : le `tasks` de
            l'enhancer et du reader n'était jamais tenté)."""
            targets = group.split('+')
            while targets:
                joined = '+'.join(targets)
                try:
                    # Les parts COPIÉES suivent leur source (`_follow_source`), dans une chaîne aussi.
                    copied = {'static': self._resync_static, 'tests': self._resync_tests,
                              **{part: (lambda twin, part=part: self._resync_copied(twin, part))
                                 for part in COPIED_GLUE}}
                    if joined in copied:
                        copied[joined](label)
                        return 'ok'
                    self._substitute(label, joined)
                except CommandError as exc:
                    empty = re.search(r'Gabarit (\w+) : rien à générer', str(exc))
                    if empty and empty.group(1) in targets and len(targets) > 1:
                        self.stdout.write(f'{joined} : {empty.group(1)} n\'a rien à générer, '
                                          f'le reste du groupe se joue')
                        targets.remove(empty.group(1))
                        continue
                    self.stderr.write(f'{joined} : {exc}')
                    return 'rien' if empty else 'refus'
                entry = next((e for e in load_registry() if e['label'] == label), {})
                record = (entry.get('substituted') or {}).get(targets[0]) or {}
                # L'ESSAI qu'on vient de jouer : `last_attempt` quand il a échoué sur un fichier
                # qui tenait (le fichier d'avant est rendu, son verdict reste `ok`).
                return (record.get('last_attempt') or record).get('verdict') or '?'
            return 'rien'

        for group in groups:
            verdicts[group] = play(group)
        for i, group in enumerate(groups):
            if verdicts[group] == 'revert' and any(verdicts[g] == 'ok' for g in groups[i + 1:]):
                self.stdout.write(f'— seconde passe : {group}')
                verdicts[group] = play(group)
        # Troisième tentative : des fichiers COPIÉS qui se citent en boucle (anonymizer : les tâches
        # copiées importent les vues, les vues copiées les tâches) ne tiennent qu'ENSEMBLE — aucune
        # seconde passe ne les débloque, aucun des deux ne tenant seul. Les groupes de CODE encore
        # revenus (hors `models`, qui juge la glu du modèle) se substituent alors en un seul.
        stuck = [g for g in groups if verdicts[g] == 'revert' and g not in ('models', 'static')]
        if len(stuck) > 1:
            union = '+'.join(dict.fromkeys(t for g in stuck for t in g.split('+')))
            self.stdout.write(f'— ensemble : {union}')
            if play(union) == 'ok':
                verdicts.update({g: 'ok' for g in stuck})
                stuck = []
                # `models` revenu AVANT l'union pouvait n'être bloqué que par un fichier qu'elle
                # vient de générer (`params` copié important `default_classes2blur` du modèle —
                # anonymizer_01, 20/10) : rejoué une fois, comme à la seconde passe.
                if verdicts.get('models') == 'revert':
                    self.stdout.write('— après l\'ensemble : models')
                    verdicts['models'] = play('models')
        # Quatrième : le `models.py` COPIÉ peut lui-même tenir le nœud — il déclare par chaîne une
        # fonction du module de tâches COPIÉ (`WAMA_INGEST['derive']` → `workers`) que le `tasks`
        # généré retire, pendant que le `models` généré, seul, perd des membres que les gabarits
        # copiés lisent encore (describer_01, 20/10). Ces groupes ne tiennent qu'avec `models` : le
        # revert d'un groupe qui le contient défait aussi ses migrations.
        if stuck and verdicts.get('models') == 'revert':
            union = '+'.join(dict.fromkeys([t for g in stuck for t in g.split('+')] + ['models']))
            self.stdout.write(f'— ensemble, modèle compris : {union}')
            if play(union) == 'ok':
                verdicts.update({g: 'ok' for g in stuck + ['models']})
        self.stdout.write('Chaîne ' + label + ' : ' + ' · '.join(f'{g}={v}' for g, v in verdicts.items()))

    # ── substitute (étape S2) ────────────────────────────────────────────────
    def _substitute(self, label: str, requested: str):
        """Remplace UN fichier copié de la jumelle par sa version GÉNÉRÉE (gabarit codegen
        sur le manifeste extrait LIVE de la SOURCE), puis re-mesure. Le fichier copié est
        préservé en `.temoin` (= la référence du diff copie↔généré). ÉCHEC → chaque fichier
        revient tel qu'il était JUSTE AVANT (`_give_back`) : jamais une jumelle morte, et jamais
        un fichier qui tenait perdu. Verdicts journalisés au registre (stage S2)."""
        import importlib

        # PLUSIEURS cibles d'un coup (`urls+views`, 2026-09-24) : quand la SOURCE renomme une
        # route, `urls` généré importe une vue que les vues de la jumelle n'ont pas encore, et
        # `views` généré retire le nom que ses urls importent — chacune seule est revertée
        # (vécu sur converter_01 : `update_job` → `update_settings`, smoke 404 dans les deux
        # ordres, l'include de la jumelle tombant à l'import). Ensemble : générées, mesurées et
        # revertées comme UNE substitution.
        targets = [c for c in (requested or '').split('+') if c]
        unknown = [c for c in targets if c not in _SUBSTITUTABLE]
        if not targets or unknown:
            raise CommandError(f'Cible inconnue : {requested} (attendu {sorted(_SUBSTITUTABLE)}, '
                               'ou plusieurs jointes par « + »).')
        # L'index généré étend `<label>/base.html`. `base` reste une cible FACULTATIVE pour une
        # jumelle dont le `base.html` COPIÉ porte du propre à l'app ; quand la source n'en a pas
        # (l'avatarizer étend directement la base commune), il n'y a rien à préserver : les
        # gabarits l'emmènent. Sinon `TemplateDoesNotExist` à chaque rendu (avatarizer_01, 20/10).
        if ('templates' in targets and 'base' not in targets
                and not (WAMA_DIR / label / 'templates' / label / 'base.html').exists()):
            targets.append('base')
        entries = load_registry()
        entry = next((e for e in entries if e['label'] == label), None)
        if not entry:
            raise CommandError(f'{label} absent du registre.')
        src = entry['generated_from']
        # Une app NÉE D'UN MANIFESTE (`create --from-manifest`) n'a pas de source à extraire : son
        # manifeste est le FICHIER d'où elle est née, complété de l'introspection de ses modèles —
        # exactement le second temps de sa création (2026-10-12 : writer_01 gardait la card d'un
        # gabarit corrigé depuis, et aucune voie ne la régénérait sans la retirer, données comprises).
        born = not src
        if born and not entry.get('from_manifest'):
            raise CommandError(f"{label} n'a ni source ni manifeste d'origine au registre.")
        # Les cibles qui TIENNENT générées avant cet essai : s'il échoue, leur fichier d'avant
        # revient et leur verdict reste.
        held_records = {c: record for c in targets
                        if (record := (entry.get('substituted') or {}).get(c) or {}).get('verdict') == 'ok'}

        # ⚠ COUPLE views↔templates (mesuré par Fabien sur describer_01, 2026-09-03) : l'index
        # GÉNÉRÉ inclut la card générique et attend le contexte des vues GÉNÉRÉES ; des vues
        # COPIÉES rendent l'autre partial au refresh et un autre contexte → page qui s'affiche,
        # boutons de card MORTS. Le smoke de l'étape 3 (HTTP 200) ne voit rien : la paire
        # incohérente REND. On refuse donc templates sans views:ok — l'inverse (views générées,
        # templates copiés) est refusé par l'ORDRE recommandé et le même argument.
        # Une app née d'un manifeste a ses vues GÉNÉRÉES dès sa naissance : le couple tient.
        if 'templates' in targets and 'views' not in targets and not born:
            v = ((entry.get('substituted') or {}).get('views') or {}).get('verdict')
            if v != 'ok':
                raise CommandError(
                    "templates et views se substituent en COUPLE : substituer `views` d'abord "
                    f"(état actuel : {v or 'jamais substitué'}). Une app dont views_gen refuse "
                    "(ex. file à modèle de liaison) garde SES templates copiés — cohérents.")

        # 1. GÉNÉRATION depuis le manifeste LIVE de la source (l'app d'origine n'est que LUE) —
        #    ou, pour une app née d'un manifeste, depuis ce manifeste.
        if born:
            manifest, src = _born_manifest(
                label, entry, fresh=label in getattr(self, '_rewritten_models', ()))
        else:
            from wama.common.manifests.ingest import extract
            manifest = extract('app', src)
        if not manifest:
            raise CommandError(f"Extraction du manifeste de {src} impossible.")
        renders = []
        for c in targets:            # tout RENDRE avant d'écrire : un refus n'écrit rien
            fname_c, mod_path, fn_name = _SUBSTITUTABLE[c]
            rendered, raison = getattr(importlib.import_module(mod_path), fn_name)(
                render_payload(manifest, c, born))
            if rendered is None:
                raise CommandError(f'Gabarit {c} : rien à générer — {raison}')
            renders.append((c, fname_c, rendered))
        fname = '+'.join(f for _c, f, _r in renders)

        # 2. SUFFIXAGE identique à la copie (la génération vise `converter`, la jumelle
        #    parle `converter_01`) + patch related_name pour models. Un gabarit peut rendre
        #    un DICT nom→contenu (multi-fichiers, ex. templates : index + card générique).
        temoin = None
        ecrits = []
        before = {}        # ce que portait chaque fichier juste avant : ce qu'un échec rend
        for c, fname_c, rendered in renders:
            fichiers = rendered if isinstance(rendered, dict) else {fname_c: rendered}
            for nom, contenu in fichiers.items():
                texte = _rename_text(contenu, src, label)
                if c == 'models':
                    texte = _patch_related_names(texte, label)
                if isinstance(rendered, dict):
                    dest_path = WAMA_DIR / label / 'templates' / label / nom
                else:
                    dest_path = WAMA_DIR / label / nom
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                if dest_path not in before:
                    before.update(_held_before([dest_path]))
                t = dest_path.with_name(dest_path.name + '.temoin')
                if dest_path.exists() and not t.exists():
                    shutil.copy2(dest_path, t)   # référence du diff, préservée UNE fois
                if temoin is None and t.exists():
                    temoin, target, text = t, dest_path, texte   # diff/revert = 1er fichier témoin
                dest_path.write_text(texte, encoding='utf-8')
                ecrits.append((dest_path, t))
                self.stdout.write(f'{dest_path.relative_to(WAMA_DIR / label)} ← GÉNÉRÉ '
                                  f'({len(texte.splitlines())} lignes)')
        if temoin is None:                     # aucun fichier préexistant (tout est neuf)
            target, text = ecrits[0][0], ecrits[0][0].read_text(encoding='utf-8')

        # 3. RE-MESURE : cohérence de paquet + check + (models → makemigrations) + smoke page.
        verdict, details = 'ok', []
        # `tasks` généré REMPLACE le module de tâches copié que le manifeste déclare sous un
        # autre nom (`workers.py`) — sinon deux enregistrements Celery de la même tâche, et un
        # import mort vers les vues copiées (cf. `tasks_gen.superseded_task_files`). Un échec le
        # ramène tel qu'il était (`before`).
        from wama.common.manifests.codegen.tasks_gen import superseded_task_files
        superseded = (superseded_task_files(manifest, _SUBSTITUTABLE['tasks'][0])
                      if 'tasks' in targets else [])
        before.update(_held_before(p for p in (WAMA_DIR / label / f for f in superseded)
                                   if p not in before))
        withdrawn = _withdraw_modules(label, superseded)
        if withdrawn:
            details.append(f'module de tâches COPIÉ remplacé par le généré, retiré : {withdrawn}')
        # Juge GÉNÉRIQUE avant tout sous-process : chaque symbole intra-paquet importé par
        # les fichiers copiés doit exister chez sa cible (classe du défaut PARAMS, 03/09).
        _non_resolus = _imports_intra_paquet_non_resolus(label)
        if _non_resolus:
            verdict = 'revert'
            details.append('symboles intra-paquet NON RÉSOLUS : '
                           + ' ; '.join(_non_resolus[:4]))
        # Même juge pour ce qu'une DÉCLARATION nomme par chaîne (`derive`, `eta`, `impl`) : rien ne
        # l'importe, il ne lève qu'au premier usage.
        _unresolved_paths = _declared_paths_unresolved(label)
        if _unresolved_paths:
            verdict = 'revert'
            details.append('déclarations par chaîne NON RÉSOLUES : '
                           + ' ; '.join(_unresolved_paths[:4]))
        # Même juge pour la glu d'un modèle : un membre perdu par le `models` généré et encore
        # LU ailleurs — AttributeError au premier lancement, sinon. Posé sur la substitution
        # qui PERD le membre : il juge tout le paquet tel qu'il restera.
        _perdus = _lost_model_members_read(label) if 'models' in targets else []
        if _perdus:
            verdict = 'revert'
            details.append('membres de modèle PERDUS encore lus : ' + ' ; '.join(_perdus[:6]))
        # Les juges qui DÉMARRENT Django (`check`, la page, la file habitée) ne partent que si le
        # paquet tient encore : un juge statique a déjà décidé du revert, et chaque démarrage
        # coûte ≈ 60 s sous WSL (2026-10-20). Ils partent en UN sous-processus (`_judge`) — sauf
        # pour `models`, où `check` doit précéder `makemigrations`.
        mig_dir = WAMA_DIR / label / 'migrations'
        mig_avant = {p.name for p in mig_dir.glob('0*.py')}
        if verdict == 'ok' and 'models' in targets:
            r = _manage(['check'])
            if r.returncode != 0:
                verdict = 'revert'
                details.append('manage.py check KO')
            else:
                r = _manage(['makemigrations', label])
                if r.returncode != 0:
                    verdict, details = 'revert', ['makemigrations KO']
                elif 'No changes detected' not in (r.stdout or ''):
                    details.append('schéma DIVERGENT (migration créée — champs en écart)')
                    # Un champ que la source n'a plus quitte la table EN DEUX TEMPS : les processus
                    # déjà lancés le nomment encore (`/anonymizer_01/` en 500, 2026-12-04).
                    retired = _detach_in_two_steps(label, [p for p in mig_dir.glob('0*.py')
                                                           if p.name not in mig_avant])
                    if retired:
                        details.append('colonnes retirées du modèle, GARDÉES en base jusqu’à la relance '
                                       f'de WAMA (`DropRetiredColumns` ensuite) : {retired}')
                    r2 = _manage(['migrate', label])
                    if r2.returncode != 0:
                        verdict, details = 'revert', ['migrate de l’écart KO']
        # ── Smoke « file HABITÉE » (mesuré le 2026-09-03, describer_01/params) : une page à
        # file VIDE ne rend AUCUNE card — un symbole de schéma disparu (`PARAMS`) ne levait
        # qu'au rendu d'une card réelle : 200 au juge, ImportError chez l'utilisateur. On
        # crée donc un témoin minimal, on rend la page, on le supprime. Témoin incréable
        # (contraintes NOT NULL propres à l'app) → NON MESURÉ, dit tel quel — jamais bloquant
        # sur l'incréabilité, toujours bloquant sur un rendu qui lève.
        item_model = ((manifest.get('body') or {}).get('processing') or {}).get('item_model')
        # La card SEULE (`card_html`) ne se mesure que quand le COUPLE views↔templates est
        # complet : des vues GÉNÉRÉES rendent le partial généré `_generic_card.html`, que des
        # templates COPIÉS n'ont pas. Au pas `views` (templates encore copiés, ordre
        # recommandé) le juge s'en abstient ; au pas `templates` — ou à un `views` rejoué après
        # — il l'exige. Sans cette règle le couple était un ordre à respecter de mémoire.
        templates_ok = ((entry.get('substituted') or {}).get('templates') or {}).get('verdict') == 'ok'
        check_card = 'templates' in targets or templates_ok
        if verdict == 'ok':
            judged = _judge(label, item_model or '', check_card, run_check='models' not in targets)
            # La CAUSE est la dernière ligne de la trace, jamais la première du flux : les 160
            # premiers caractères de stderr étaient un FutureWarning de torch (mesuré le
            # 2026-09-22 sur describer_01 — verdict illisible).
            cause, stage = _last_cause(judged.stdout, judged.stderr), _judge_stage(judged)
            if judged.returncode == 2:
                details.append('file habitée NON MESURÉE (témoin incréable — contraintes app)')
            elif judged.returncode != 0:
                verdict = 'revert'
                if stage in ('boot', 'check'):
                    details.append('manage.py check KO')
                elif stage == 'page':
                    details.append(f"smoke /{label}/ KO ({cause})")
                else:
                    details.append(f'smoke file HABITÉE KO — le rendu de card lève ({cause})')

        # 4. Diff compact copie↔généré (le DÉTECTEUR : chaque écart est un fait).
        # Un fichier NEUF n'a pas de témoin (`tasks.py` d'une app qui loge ses tâches dans
        # `workers.py` — describer_01, 2026-10-07) : rien à comparer, mais le verdict et le
        # registre doivent suivre. `temoin.exists()` sur None levait APRÈS l'écriture : fichier
        # généré en place, module copié retiré, aucun verdict ni retour au témoin.
        if temoin is not None and temoin.exists():
            a = temoin.read_text(encoding='utf-8').splitlines()
            b = text.splitlines()
            import difflib
            delta = [l for l in difflib.unified_diff(a, b, lineterm='') if l[:1] in '+-'
                     and not l.startswith(('+++', '---'))]
            details.append(f'diff copie↔généré : {len(delta)} lignes')

        # 4 bis. Gabarits qui TIENNENT : les cards COPIÉES que plus rien ne nomme partent en
        # témoin (`_dead_copied_templates`) — rétablies par `revert templates`.
        if verdict == 'ok' and 'templates' in targets:
            dead = _withdraw_modules(label, _dead_copied_templates(label))
            if dead:
                details.append(f'gabarits copiés que plus rien ne nomme, mis en témoin : {dead}')

        # 5. Échec → chaque fichier revient tel qu'il était JUSTE AVANT (jamais une jumelle
        # morte) ; sinon journal. Un fichier NEUF est retiré, un module de tâches retiré revient.
        # Ce n'est plus le `.temoin` (2026-11-29) : voir `_give_back`.
        if verdict == 'revert':
            _give_back(before)
            # Le COUPLE se défait ensemble : des templates qui échouent laissaient des vues
            # GÉNÉRÉES servir des templates COPIÉS — card_html en 500 (composer_01, 22/09).
            # Des templates qui TENAIENT générés reviennent générés : le couple tient, les vues
            # restent.
            if 'templates' in targets and 'views' not in targets and not templates_ok:
                v_path = WAMA_DIR / label / 'views.py'
                v_temoin = v_path.with_name('views.py.temoin')
                if v_temoin.exists() and 'manifest-gen' in v_path.read_text(
                        encoding='utf-8', errors='replace')[:600]:
                    shutil.copy2(v_temoin, v_path)
                    entry.setdefault('substituted', {})['views'] = {
                        'verdict': 'reverted-couple', 'details': ['templates revenus au témoin'],
                        'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
                    details.append('views.py REVENU au témoin avec les templates (couple)')
            # Revert COMPLET côté schéma (défaut mesuré au 1er run : la migration divergente
            # restait APPLIQUÉE avec le modèle revenu au témoin) : désappliquer puis retirer
            # les fichiers de migration créés par CETTE substitution.
            nouvelles = sorted({p.name for p in mig_dir.glob('0*.py')} - mig_avant)
            if nouvelles:
                derniere_saine = sorted(mig_avant)[-1].split('_', 1)[0] if mig_avant else 'zero'
                _manage(['migrate', label, derniere_saine, '--skip-checks'])
                for n in nouvelles:
                    (mig_dir / n).unlink(missing_ok=True)
                details.append(f'migrations divergentes désappliquées/retirées : {nouvelles}')
            self.stderr.write(self.style.ERROR(
                f'ÉCHEC — {fname} REVENU à ce qu\'il était avant'
                + (f' ({", ".join(sorted(held_records))} : la version générée qui tenait reste)'
                   if held_records else '')
                + '. TROU documenté : ' + ' ; '.join(details)))
        else:
            self.stdout.write(self.style.SUCCESS(
                f'{requested} : GÉNÉRÉ tient ({" ; ".join(details) or "aucun écart"})'))
            if born and 'models' in targets:
                # Ce processus garde l'ancienne classe : la suite de la chaîne relit à neuf.
                self._rewritten_models = {*getattr(self, '_rewritten_models', ()), label}
            if born:
                # Régénérer une app née d'un manifeste RELIT aussi ce que le registre en retient
                # (fiche de catalogue, déclarations) : sinon une facette ajoutée au manifeste ne
                # l'atteint jamais. Servi au prochain démarrage, comme les fichiers générés.
                facts = born_registry_facts(manifest, label)
                moved = sorted(k for k, v in facts.items() if entry.get(k) != v)
                entry.update(facts)
                self.stdout.write(f"registre relu du manifeste : {', '.join(moved) or 'inchangé'}")
        attempt = {'verdict': verdict, 'details': details,
                   'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        for c in targets:
            # Le registre suit le DISQUE : une cible qui tenait générée et dont le nouvel essai
            # échoue reste générée (son verdict `ok` d'avant), l'essai manqué gardé à côté
            # (`last_attempt`, que lit la chaîne) ; un essai qui tient l'efface.
            held = held_records.get(c) if verdict == 'revert' else None
            entry.setdefault('substituted', {})[c] = (
                {**held, 'last_attempt': attempt} if held else dict(attempt))
        if not born:    # une app née d'un manifeste garde son stade de naissance (`S2-de-zero`)
            entry['stage'] = ('S2-partiel'
                              if any(v.get('verdict') == 'ok'
                                     for v in entry['substituted'].values()) else entry['stage'])
        _save_entry(entry)

    # ── converge : MESURER la distance jumelle ↔ original ──────────────────────
    def _converge(self, label: str):
        """La jumelle fait-elle ce que fait l'ORIGINAL ? (décision de Fabien, 2026-10-07)

        Deux mesures, rien d'autre : (1) chaque fichier substituable est GÉNÉRÉ et tient (les
        verdicts de `substitute`, relus au registre) ; (2) les tests PROPRES de l'original,
        copiés dans la jumelle, passent CONTRE elle — l'oracle de son comportement spécifique
        (sa glu), que les contrats génériques ne connaissent pas. Convergée = les deux.

        Ces tests ne jugent PAS une substitution (ils visent la glu par ses noms privés) et la
        suite complète les écarte (`runners`) : ils ne servent qu'ici. Une app NOUVELLE, sans
        original, n'a pas cette mesure — elle a les contrats génériques, la batterie nocturne et
        les tests d'usage écrits à sa génération.
        """
        entry = next((e for e in load_registry() if e.get('label') == label), None)
        if not entry:
            raise CommandError(f'{label} absent du registre.')
        subs = entry.get('substituted') or {}
        pending = [t for t in CONVERGENCE_TARGETS if (subs.get(t) or {}).get('verdict') != 'ok']
        self.stdout.write(f'{label} ← {entry.get("generated_from") or "manifeste"} : '
                          f'fichiers encore COPIÉS {pending or "aucun"}')
        r = _manage(['test', f'wama.{label}', '--keepdb'])
        run = parse_test_run((r.stdout or '') + '\n' + (r.stderr or ''))
        if run['ran'] is None:
            self.stdout.write(f'  tests de l\'original : NON MESURÉ ({_last_cause(r.stdout, r.stderr)})')
        else:
            self.stdout.write(f"  tests de l'original contre la jumelle : {run['ran']} lancés, "
                              f"{run['failures']} échec(s), {run['errors']} erreur(s), "
                              f"{run['skipped']} sauté(s)")
        converged = (not pending and bool(run['ran'])
                     and run['failures'] == 0 and run['errors'] == 0)
        entry = next((e for e in load_registry() if e.get('label') == label), entry)
        entry['convergence'] = {
            'copied_targets': pending, 'tests': run, 'converged': converged,
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        _save_entry(entry)
        style = self.style.SUCCESS if converged else self.style.WARNING
        self.stdout.write(style(f'{label} : {"CONVERGÉE" if converged else "pas encore convergée"}'))

    # ── revert (retour MANUEL au témoin) ─────────────────────────────────────
    def _resync_static(self, label: str):
        """Le `static/` d'une jumelle SUIT sa source : recopié avec le renommage de sa création
        (`_copy_package(only='static')`), copies orphelines retirées, puis servi par
        `collectstatic` — le mécanisme du démarrage, pas une copie à la main de `staticfiles/`.

        Pourquoi (2026-10-12, relevé par l'instance « aperçu ») : aucune cible de `substitute` ne
        couvre `static/`, il n'y a pas de gabarit JS. Le JS d'une jumelle restait la copie du jour
        de sa création — `reader_01` interceptait encore le double-clic que le reader avait rendu
        à la visionneuse commune. Une jumelle née d'un manifeste n'a pas de source à suivre."""
        entry, src, written, orphans = self._follow_source(label, 'static', 'son static/')
        # L'écho servi (`staticfiles/<label>/`) est retiré puis recollecté : `collectstatic` copie
        # sans retirer, un fichier disparu de la source y resterait servi.
        echo = BASE_DIR / 'staticfiles' / label
        if echo.exists():
            shutil.rmtree(echo, ignore_errors=True)
        r = _manage(['collectstatic', '--noinput'])
        details = [f'{len(written)} fichier(s) recopié(s) de {src}',
                   f'{len(orphans)} copie(s) orpheline(s) retirée(s)',
                   'collectstatic ' + ('OK' if r.returncode == 0
                                       else f'KO ({_last_cause(r.stdout, r.stderr)})')]
        entry.setdefault('substituted', {})['static'] = {
            'verdict': 'ok' if r.returncode == 0 else 'collectstatic-ko', 'details': details,
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        _save_entry(entry)
        style = self.style.SUCCESS if r.returncode == 0 else self.style.ERROR
        self.stdout.write(style(f'static : ' + ' ; '.join(details)))

    def _resync_tests(self, label: str):
        """Les tests COPIÉS d'une jumelle SUIVENT leur source — l'oracle de sa convergence
        (`converge`, décision de Fabien du 2026-10-07) : recopiés avec le renommage de sa création
        (`_copy_package(only='tests')`, depuis le texte de la SOURCE, donc jamais renommés deux
        fois), et les copies dont la source a disparu retirées.

        Pourquoi (2026-11-27) : la copie restait celle du jour de la création. Celle de
        `synthesizer_01` importait encore `tool_api.synthesize_text`, retiré de la source le
        2026-11-26 (`REMOVAL_LEDGER R250`) — la distance mesurée mêlait la jumelle et un oracle
        périmé. Une jumelle née d'un manifeste n'a pas de source à suivre."""
        entry, src, written, orphans = self._follow_source(label, 'tests', 'ses tests')
        details = [f'{len(written)} module(s) de test recopié(s) de {src}',
                   f'{len(orphans)} copie(s) orpheline(s) retirée(s)']
        entry.setdefault('substituted', {})['tests'] = {
            'verdict': 'ok', 'details': details,
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        _save_entry(entry)
        self.stdout.write(self.style.SUCCESS('tests : ' + ' ; '.join(details)))

    def _resync_copied(self, label: str, part: str = 'utils'):
        """La GLU COPIÉE d'une jumelle (`COPIED_GLUE` : son `utils/`, son `backends/`, ses
        scénarios nocturnes) SUIT sa source, comme son `static/` et ses tests : aucun gabarit ne
        l'écrit (`model_config`, `auto_model`, une route de backend…), aucun geste n'y écrit (la
        glu d'une tâche va aux tâches). Pourquoi (2026-12-01, revérification de l'alignement de
        l'imager) : `imager_01` gardait la copie du 06/11 — `get_model_defaults` et la table des
        tailles, retirés de la source (`REMOVAL_LEDGER R260`, `R261`). Une jumelle née d'un
        manifeste n'a pas de source."""
        name, what = COPIED_GLUE[part]
        # Du PYTHON recopié : jugé comme une substitution — `manage.py check` après la copie, et la
        # copie d'avant rendue s'il casse (revérification du 2026-12-01 ; le static et les tests ne
        # sont pas importés au démarrage, cette glu l'est).
        twin_part = WAMA_DIR / label / name
        before = ({p: p.read_bytes() for p in ([twin_part] if twin_part.is_file()
                                               else twin_part.rglob('*'))
                   if p.is_file() and '__pycache__' not in p.parts} if twin_part.exists() else {})
        entry, src, written, orphans = self._follow_source(label, name, what)
        r = _manage(['check'])
        if r.returncode != 0:
            for path in set(written) - set(before):
                path.unlink(missing_ok=True)
            for path, content in before.items():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            cause = _last_cause(r.stdout, r.stderr)
            entry.setdefault('substituted', {})[part] = {
                'verdict': 'revert', 'details': [f"manage.py check KO ({cause}) — copie d'avant rendue"],
                'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
            _save_entry(entry)
            raise CommandError(f"{part} : la copie de {src} casse la jumelle ({cause}) — "
                               "la copie d'avant est rendue.")
        details = [f'{len(written)} fichier(s) recopié(s) de {src}',
                   f'{len(orphans)} copie(s) orpheline(s) retirée(s)', 'manage.py check OK']
        entry.setdefault('substituted', {})[part] = {
            'verdict': 'ok', 'details': details,
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        _save_entry(entry)
        self.stdout.write(self.style.SUCCESS(f'{part} : ' + ' ; '.join(details)))

    def _follow_source(self, label: str, only: str, what: str):
        """La part COPIÉE `only` d'une jumelle (`static`, `tests`, une part de `COPIED_GLUE` —
        un dossier ou un fichier de premier niveau) recopiée depuis sa
        source avec le renommage de sa création (`_copy_package(only=…)`, depuis le texte de la
        SOURCE, donc jamais renommée deux fois), et les copies dont la source a disparu retirées.
        Rend `(entrée du registre, source, écrits, orphelins)` — le corps commun de ces cibles."""
        from wama.common.sandbox import is_test_module
        entry = next((e for e in load_registry() if e['label'] == label), None)
        if not entry:
            raise CommandError(f'{label} absent du registre.')
        src = entry.get('generated_from')
        if not src:
            raise CommandError(f"{label} est née d'un manifeste : {what} n'a pas de source "
                               "à suivre.")
        twin_dir = WAMA_DIR / label

        def followed(path):
            rel = path.relative_to(twin_dir).parts
            if any(part in SKIP_DIRS for part in rel):
                return False
            return (path.suffix == '.py' and is_test_module(rel)) if only == 'tests' else rel[0] == only
        before = ({p for p in twin_dir.rglob('*') if p.is_file() and followed(p)}
                  if twin_dir.is_dir() else set())
        written = set(_copy_package(src, label, only=only))
        orphans = sorted(before - written)
        for path in orphans:
            path.unlink()
        return entry, src, written, orphans

    def _revert(self, label: str, target: str):
        """Ramène UNE cible substituée à sa copie témoin (`.temoin`) — le geste qu'aucun
        outil n'offrait quand la substitution avait « tenu » au smoke mais cassait à
        l'usage (describer_01, 2026-09-03 : templates générés × views copiées — page 200,
        boutons morts). Fichier GÉNÉRÉ sans témoin (neuf, marqué manifest-gen) → retiré."""
        if target not in _SUBSTITUTABLE:
            raise CommandError(f'Cible inconnue : {target} (attendu {sorted(_SUBSTITUTABLE)}).')
        entries = load_registry()
        entry = next((e for e in entries if e['label'] == label), None)
        if not entry:
            raise CommandError(f'{label} absent du registre.')

        fname = _SUBSTITUTABLE[target][0]
        if target == 'templates':
            candidates = sorted((WAMA_DIR / label / 'templates' / label).glob('*.html'))
        else:
            candidates = [WAMA_DIR / label / fname]
        restored, removed = [], []
        for p in candidates:
            if not p.is_file():
                continue
            t = p.with_name(p.name + '.temoin')
            if t.exists():
                shutil.copy2(t, p)
                restored.append(p.name)
            elif 'manifest-gen' in p.read_text(encoding='utf-8', errors='replace')[:600]:
                p.unlink()
                removed.append(p.name)
        if target == 'tasks':
            # Les modules de tâches COPIÉS que la substitution avait retirés (`workers.py`)
            # reviennent avec elle : leur témoin est le seul `.py.temoin` sans `.py` en face.
            for t in sorted((WAMA_DIR / label).glob('*.py.temoin')):
                p = t.with_name(t.name[:-len('.temoin')])
                if p.name != fname and not p.exists():
                    shutil.copy2(t, p)
                    restored.append(p.name)
        if target == 'templates':
            # Les cards COPIÉES mises en témoin quand les gabarits générés ont tenu
            # (`_dead_copied_templates`) reviennent avec les copies : même règle que ci-dessus.
            for t in sorted((WAMA_DIR / label / 'templates' / label).glob('*.html.temoin')):
                p = t.with_name(t.name[:-len('.temoin')])
                if not p.exists():
                    shutil.copy2(t, p)
                    restored.append(p.name)
        if not restored and not removed:
            raise CommandError(f'{target} : aucun témoin ni fichier généré — rien à ramener.')

        # Smoke : la jumelle revenue doit RENDRE (même juge que la substitution, page seule).
        smoke = _judge(label)
        state = 'OK' if smoke.returncode == 0 else f'KO ({_last_cause(smoke.stdout, smoke.stderr)})'

        entry.setdefault('substituted', {})[target] = {
            'verdict': 'reverted-manuel',
            'details': [f'restaurés : {restored}', f'retirés : {removed}', f'smoke {state}'],
            'at': datetime.now(timezone.utc).isoformat(timespec='seconds')}
        _save_entry(entry)
        style = self.style.SUCCESS if smoke.returncode == 0 else self.style.ERROR
        self.stdout.write(style(
            f'{target} REVENU au témoin — restaurés {restored}, retirés {removed}, '
            f'smoke /{label}/ {state}. ⚠ Recharger gunicorn pour servir la copie.'))

    # ── remove ─────────────────────────────────────────────────────────────────
    def _clear_test_database(self, label: str) -> None:
        """Défait la jumelle dans la base de TEST conservée (`--keepdb`), puis VÉRIFIE qu'il
        n'y reste rien d'elle — ni table, ni migration enregistrée ; sinon `CommandError`.

        Cette base porte aussi les tables de la jumelle : recréée sous le même label, elle y
        garderait l'ANCIEN schéma (2026-10-05, `writer_01` recréé avec `draft_file` —
        `file_references` interroge toutes les tables à champ fichier, la colonne manquait, les
        tests d'AUTRES apps tombaient). Et `migrate zero` seul ne suffisait pas : devant des
        tables SANS leur migration enregistrée il répond 0 et ne retire rien (2026-11-28,
        `converter_01` — recréée, toute suite de toute session échouait au montage, `relation …
        already exists`). Ces tables sont alors rattachées à la première migration (`--fake`),
        celle qui les crée, puis défaites par la même route. Sans base de test, rien à faire."""
        name = _test_database_name()
        env = {'WAMA_DB_NAME': name}    # la variable que `settings.py` lit pour le nom de la base

        def migrate(*target):
            r = _manage(['migrate', label, *target, '--skip-checks'], env=env)
            self.stdout.write(f'  base de test ({name}) : migrate {label} {" ".join(target)} → '
                              f'rc={r.returncode}')
            if r.returncode != 0:
                for line in (r.stderr or r.stdout or '').strip().splitlines()[-3:]:
                    self.stdout.write(f'    {line}')

        left = _test_database_leftovers(label)
        if left is None:
            self.stdout.write(f'  base de test ({name}) : absente ou injoignable — rien à y retirer')
            return
        tables, recorded = left
        if recorded:
            migrate('zero')
            tables, recorded = _test_database_leftovers(label) or (tables, recorded)
        if tables and not recorded:
            first = sorted(p.stem for p in (WAMA_DIR / label / 'migrations').glob('0*.py'))[:1]
            if first:
                migrate(first[0], '--fake')
                migrate('zero')
                tables, recorded = _test_database_leftovers(label) or (tables, recorded)
        if tables or recorded:
            raise CommandError(
                f'la base de test {name} porte encore {label} — tables {tables}, migrations '
                f'enregistrées {recorded}. Rien retiré : recréée ainsi, la jumelle ferait échouer '
                'au montage toute suite lancée avec `--keepdb`.')
        self.stdout.write(f'  base de test ({name}) : rien de {label}')

    def _remove(self, label: str):
        if not LABEL_RE.match(label):
            raise CommandError(f'Label jumeau invalide : {label} (attendu <app>_NN).')
        entries = load_registry()
        if label not in {e['label'] for e in entries}:
            raise CommandError(f'{label} absent du registre {REGISTRY_PATH}.')

        # 1. Tables : migrate zero PENDANT que la jumelle est encore enregistrée.
        # --skip-checks : une jumelle CASSÉE (clash de modèles, import raté) bloquerait le
        # system check du sous-process — le retrait doit toujours pouvoir nettoyer (œuf/poule
        # mesuré au pilote : le premier essai raté était indéboulonnable sans ça).
        # Aucune migration écrite (une création qui a échoué AVANT le premier makemigrations —
        # vécu le 2026-09-30 sur la 1ʳᵉ app de zéro, modèle refusé par le check) : aucune table
        # à retirer, et `migrate zero` buterait sur le même check système. Rien à désappliquer.
        has_migrations = any((WAMA_DIR / label / 'migrations').glob('0*.py'))
        # 0. La base de TEST d'abord (`_clear_test_database`) : si elle garde quelque chose de la
        # jumelle, le retrait s'arrête là, AVANT d'avoir touché la base réelle, le registre ou le
        # paquet. L'ordre inverse laissait une jumelle enregistrée sans ses tables réelles ; dans
        # celui-ci, un échec plus bas laisse une base de test que le prochain `--keepdb` remonte.
        if has_migrations:
            self._clear_test_database(label)
        r = (_manage(['migrate', label, 'zero', '--skip-checks']) if has_migrations
             else subprocess.CompletedProcess([], 0, '', ''))
        self.stdout.write(f'  manage.py migrate {label} zero → '
                          f'{"rc=%d" % r.returncode if has_migrations else "sans objet (aucune migration)"}')
        if r.returncode != 0:
            for line in (r.stderr or r.stdout).strip().splitlines()[-5:]:
                self.stdout.write(f'    {line}')
            raise CommandError('migrate zero a échoué — rien retiré (relancer après correction).')
        # `migrate zero` répond 0 quand il n'a rien à défaire — y compris devant des tables dont
        # la migration n'est pas enregistrée. La base réelle se LIT donc aussi ; elle ne se répare
        # pas d'office (ce sont des données) : le retrait s'arrête et les nomme.
        if has_migrations:
            from django.db import connection
            tables, recorded = _twin_leftovers(connection, label)
            if tables or recorded:
                raise CommandError(
                    f'la base réelle porte encore {label} après `migrate zero` — tables {tables}, '
                    f'migrations enregistrées {recorded}. Registre et paquet laissés en place.')

        # 1 bis. Révisions de ses éléments (`common.ItemRevision`, désignées par app + type +
        # numéro) : sans cette purge, la jumelle RECRÉÉE sous le même label repart à l'élément
        # n°1 et hérite de l'historique des anciens — mesuré le 2026-10-01 sur writer_01, un
        # élément neuf portait une « révision 1 » qu'il n'avait jamais produite.
        from wama.common.models import ItemRevision
        purged, _ = ItemRevision.objects.filter(app=label).delete()
        self.stdout.write(f'  révisions de {label} purgées : {purged}')

        # 2. Registre puis package (l'ordre inverse laisserait une entrée orpheline,
        #    inoffensive grâce à la garde sandbox_labels(), mais sale).
        developers = app_contributors(label)
        _drop_entry(label)
        target = WAMA_DIR / label
        if target.exists():
            shutil.rmtree(target)
        # Écho collectstatic de la jumelle (staticfiles/<label>/ — ramassé par le restart) :
        # retiré aussi, sinon il traîne orphelin (constat Fabien 18/08 ; gitignoré par ailleurs).
        echo = BASE_DIR / 'staticfiles' / label
        if echo.exists():
            shutil.rmtree(echo, ignore_errors=True)
        self.stdout.write(self.style.SUCCESS(
            f'Jumelle {label} retirée (tables, registre, package). '
            '⚠ Redémarrer gunicorn/workers.'))
        # Un compte supprimé qui n'attendait plus qu'elle peut partir. Sans quoi, le passage de la nuit le fera.
        try:
            from wama.accounts.closure import resume
            resume(developers)
        except Exception as exc:
            self.stdout.write(f'  départ de {", ".join(developers)} : repris cette nuit ({exc!r})')
