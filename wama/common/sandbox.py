"""Bac à sable d'apps — jumelles EXÉCUTABLES (route §10.3, marche S, actée Fabien 2026-08-18).

Registre des apps-jumelles (`wama/sandbox_apps.json`, GITIGNORÉ — un bac à sable est jetable)
+ points d'injection runtime : une jumelle `converter_01` coexiste avec l'app en place pour
comparaison visuelle (Playwright côte à côte) et diff code dé-suffixé.

Consommateurs des helpers (injection au chargement, AUCUNE édition de fichier par jumelle) :
  - `settings.py`            → INSTALLED_APPS += sandbox_installed_apps()
  - `wama/urls.py`           → urlpatterns += sandbox_urlpatterns()
  - `accounts/permissions.py`→ inject_sandbox_access(DEFAULT_APP_ACCESS, APP_GROUP)
  - `common/app_registry.py` → inject_sandbox_catalog(APP_CATALOG)  (badge « BAC À SABLE »,
                               marqueur generated_from ; EXCLU de la grille de conformité)

Module PUR côté lecture (json/pathlib seulement au niveau module) : importable par settings
sans effet de bord. La commande `manage.py app_sandbox` (create/drop/list) est l'UNIQUE
écrivain du registre — jamais de nettoyage à la main.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

#: Registre des jumelles — au niveau du package wama/ (comme settings), gitignoré.
REGISTRY_PATH = Path(__file__).resolve().parent.parent / 'sandbox_apps.json'

#: Suffixe réglementaire : `_NN` (deux chiffres) — identifiant Python ET slug URL valides.
LABEL_RE = re.compile(r'^(?P<base>[a-z_]+)_(?P<num>\d{2})$')


#: Dernière lecture du registre, rejouée tant que le fichier n'a pas changé (même mtime et taille).
_REGISTRY_CACHE = {'stamp': None, 'data': []}


def load_registry() -> list:
    """Liste des jumelles [{label, generated_from, created, created_by?}] — [] si registre
    absent/illisible. `created_by` (2026-09-03, demande Fabien) = username du CRÉATEUR ;
    absent/vide = app d'opérateur CLI. Qui l'ouvre et qui la développe : ses auteurs, un administrateur,
    et toute personne à qui elle est partagée, dans le mode du partage (`accounts/app_access.py`, 2026-12-30).

    Relu seulement s'il a CHANGÉ (2026-10-02) : le menu le lisait 26 fois par page, une lecture
    et une analyse JSON sur /mnt/d à chaque fois. Un `stat` suffit à savoir s'il a bougé ; la
    copie rendue est neuve, un appelant ne peut pas altérer le cache."""
    try:
        st = REGISTRY_PATH.stat()
        stamp = (st.st_mtime_ns, st.st_size)
        if stamp != _REGISTRY_CACHE['stamp']:
            data = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
            _REGISTRY_CACHE['data'] = data if isinstance(data, list) else []
            _REGISTRY_CACHE['stamp'] = stamp
        return [dict(e) if isinstance(e, dict) else e for e in _REGISTRY_CACHE['data']]
    except FileNotFoundError:
        return []
    except Exception:
        # Un registre PRÉSENT mais illisible n'est pas « aucune jumelle » : lu au démarrage, il
        # retire TOUTES les jumelles du processus (vécu le 2026-11-02, gunicorn démarré pendant
        # que le registre était faux : aucune route, aucune card au catalogue) — jamais en silence.
        import logging
        logging.getLogger('wama.sandbox').warning(
            "Registre des bacs à sable illisible (%s) — aucune jumelle chargée", REGISTRY_PATH,
            exc_info=True)
        return []


def twin_source(label: str) -> str:
    """App SOURCE d'une jumelle ('' si ce label n'en est pas une).

    Permet aux registres INDEXÉS PAR NOM D'APP de servir une jumelle sans qu'elle y soit
    déclarée — une jumelle témoin EST le même code, donc les mêmes déclarations.
    `inject_sandbox_catalog` fait déjà ce clonage pour `APP_CATALOG` ; tout autre registre
    du même genre doit passer par ici plutôt que de rester muet.
    1er consommateur : `common/utils/app_modes.get_app_modes` (2026-09-04).
    """
    for e in load_registry():
        if e.get('label') == label:
            return e.get('generated_from') or ''
    return ''


def declaring_app(app: str) -> str:
    """L'app dont la DÉCLARATION fait foi pour `app` : elle-même, ou sa SOURCE si c'est une
    jumelle. Les registres indexés par app qui servent une jumelle passent par ici (le catalogue
    des modèles : une jumelle LIT les modèles de sa source, elle n'en duplique aucune ligne)."""
    return twin_source(app) or app


def retarget_callable(fn, label: str):
    """Un geste de l'app SOURCE re-ciblé sur une jumelle : `fn` appelé avec `app_label=label` FIXÉ
    (un `app_label` passé par l'appelant est écrasé). Le contrat des importeurs (« Envoyer vers… »,
    `filemanager.views.importer_for`, 2026-08-30) et des outils de création de l'assistant
    (`tool_api._register_twin_creators`, 2026-10-29) — une règle, deux consommateurs.
    None si `fn` ne sait pas être re-ciblé (pas de paramètre `app_label`) : plutôt pas de geste
    qu'un geste qui écrirait dans l'app ORIGINALE (une jumelle qui agit sur son original ne mesure
    plus rien)."""
    import functools
    import inspect
    try:
        if 'app_label' not in inspect.signature(fn).parameters:
            return None
    except (TypeError, ValueError):
        return None

    @functools.wraps(fn)
    def retargeted(*args, **kwargs):
        kwargs['app_label'] = label
        return fn(*args, **kwargs)
    return retargeted


def _retarget(value, src: str, label: str):
    """Une déclaration de la source, ses chemins `wama.<src>.…` re-ciblés sur le paquet de la
    jumelle. Un module `workers` devient `tasks` quand la jumelle a le sien généré : la
    substitution `tasks` REMPLACE `workers.py` (Celery autodécouvre les deux noms, la même tâche
    serait enregistrée deux fois — règle de `app_sandbox substitute`)."""
    if isinstance(value, dict):
        return {k: _retarget(v, src, label) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return type(value)(_retarget(v, src, label) for v in value)
    if not isinstance(value, str) or not value.startswith(f'wama.{src}.'):
        return value
    moved = f'wama.{label}.' + value[len(f'wama.{src}.'):]
    base = Path(__file__).resolve().parent.parent / label
    if moved.startswith(f'wama.{label}.workers.') and not (base / 'workers.py').exists() \
            and (base / 'tasks.py').exists():
        moved = moved.replace(f'wama.{label}.workers.', f'wama.{label}.tasks.', 1)
    return moved


def _paths_in(value, prefix: str) -> list:
    """Les chemins pointés `prefix…` que porte une déclaration (dicts et listes imbriqués)."""
    if isinstance(value, dict):
        return [p for v in value.values() for p in _paths_in(v, prefix)]
    if isinstance(value, (list, tuple)):
        return [p for v in value for p in _paths_in(v, prefix)]
    return [value] if isinstance(value, str) and value.startswith(prefix) else []


def module_level_statements(body):
    """Les instructions exécutées AU NIVEAU DU MODULE, blocs compris : un nom posé dans un
    `try:`/`if`/`with` de tête est exposé comme un autre (`MODELS_ROOT` de l'anonymizer, posé
    dans un `try/except ImportError` — faux « absent » mesuré le 2026-10-07). On ne descend
    jamais dans une fonction ni une classe : leurs noms sont locaux. Lue aussi par `models_gen`
    (les constantes d'un `models.py` source, 2026-11-10)."""
    import ast
    for n in body:
        yield n
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for field in ('body', 'orelse', 'finalbody'):
            yield from module_level_statements(getattr(n, field, None) or [])
        for h in getattr(n, 'handlers', None) or []:
            yield from module_level_statements(h.body)


def exposed_names(tree) -> set:
    """Les noms qu'un module EXPOSE (arbre AST) : définis, affectés ou importés au niveau du
    module, blocs de tête compris. LA lecture du bac à sable — le juge d'imports de
    `app_sandbox` et `resolves` (injection des registres) la partagent depuis le 2026-10-12 ;
    la seconde l'avait recopiée sans les blocs de tête."""
    import ast
    names = set()
    for n in module_level_statements(tree.body):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, ast.Assign):
            names.update(t.id for t in n.targets if isinstance(t, ast.Name))
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
            names.add(n.target.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name.split('.')[0]) for a in n.names)
    return names


def resolves(dotted: str, root: Path = None) -> bool:
    """Le chemin pointé `wama.<…>` désigne-t-il un module, ou un nom DÉFINI au niveau d'un module,
    lu sur le disque SANS RIEN IMPORTER (le module reste pur : il est lu par settings) ?

    Ce qu'une jumelle peut réellement faire tourner (2026-10-12) : la triade de l'assistant
    nomme les fonctions de lancement des VUES de l'app (`_task_for`, la remise à zéro du ▶) ;
    une jumelle aux vues RÉGÉNÉRÉES peut ne pas les avoir — l'injecter quand même ferait un outil
    qui lève au premier appel, et une grille qui le compte vert.

    `root` : le dossier qui contient le premier segment du chemin (défaut : celui de `wama/`) —
    le juge de substitution y passe le dossier des apps, et lit `<jumelle>.<…>`."""
    import ast
    parts = dotted.split('.')
    root = root or Path(__file__).resolve().parent.parent.parent      # le dossier qui contient wama/
    for cut in range(len(parts), 0, -1):
        base = root.joinpath(*parts[:cut])
        module = base / '__init__.py' if (base / '__init__.py').is_file() else base.with_suffix('.py')
        if not module.is_file():
            continue
        rest = parts[cut:]
        if not rest:
            return True
        try:
            tree = ast.parse(module.read_text(encoding='utf-8'))
        except (OSError, SyntaxError, ValueError):
            return False
        return rest[0] in exposed_names(tree)
    return False


def manifest_key(label: str) -> str:
    """La clé du manifeste d'où est NÉE une app de zéro : la base de son label —
    `app_sandbox create --from-manifest` la nomme `<clé>_NN` (`_next_label`). Ses déclarations
    écrivent leurs chemins pour cette clé (`wama.writer.params`), comme le corpus."""
    match = LABEL_RE.match(label or '')
    return match.group('base') if match else ''


def inject_sandbox_registry(registry: dict, *, runnable=None, born=None) -> None:
    """Entrées d'un registre INDEXÉ PAR APP pour les jumelles : la déclaration de la source,
    chemins re-ciblés (`_retarget`). Décision de Fabien (2026-10-06) : une jumelle expose ce que
    son app source expose — mais SEULEMENT ce que l'exécution peut réellement faire tourner :
    chaque chemin re-ciblé doit se RÉSOUDRE dans le paquet de la jumelle (`resolves`), et
    `runnable(label)` écarte en plus une entrée qui mènerait à un appel impossible (le nœud studio
    d'une jumelle sans outil de création). Consommateurs : `TRIAD_SPECS` (tool_api),
    `GENERIC_APPS` (studio).

    Une app NÉE D'UN MANIFESTE (sans source) reçoit l'entrée que SA déclaration porte (2026-11-01,
    décision de Fabien : « on porte tout, régénérable ») : `born(declarations)` la tire des
    facettes stockées à sa naissance (`born_declaration`), chemins écrits pour la clé du manifeste
    et re-ciblés de même, sous le même juge `resolves`. Sans `born`, ou sans déclaration, rien."""
    import copy
    for e in load_registry():
        label, src = e.get('label'), e.get('generated_from')
        if not label or label in registry:
            continue
        if src:
            if src not in registry:
                continue
            declared, written_for = registry[src], src
        elif born is not None and e.get('from_manifest'):
            declared, written_for = born(e.get('declarations') or {}), manifest_key(label)
            if not declared or not written_for:
                continue
        else:
            continue
        if label not in sandbox_labels() or (runnable is not None and not runnable(label)):
            continue
        entry = _retarget(copy.deepcopy(declared), written_for, label)
        if all(resolves(p) for p in _paths_in(entry, f'wama.{label}.')):
            registry[label] = entry
            # Les SURFACES de domaine de la source (`enhancer.audio` → `enhancer_01.audio`,
            # 2026-11-25) : la jumelle porte les mêmes modèles d'élément, et sans leur entrée
            # l'élément audio d'`enhancer_01` n'avait ni lancement ni suivi à l'assistant.
            for surface, twin_surface in (surface_pairs(src, label) if src else ()):
                if surface not in registry or twin_surface in registry:
                    continue
                entry = _retarget(copy.deepcopy(registry[surface]), src, label)
                if all(resolves(p) for p in _paths_in(entry, f'wama.{label}.')):
                    registry[twin_surface] = entry


def surface_pairs(src: str, dst: str) -> list:
    """`[(clé de la source, clé de la jumelle)]` — une par domaine de la source qui a son propre
    modèle d'élément (`app_modes.domain_surface` : `enhancer.audio` → `enhancer_01.audio`). Lue
    par la copie d'une jumelle (`app_sandbox._surface_renames`) et par les registres indexés par
    app qui la servent (`inject_sandbox_registry`)."""
    from wama.common.utils.app_modes import DOMAIN_SEPARATOR, domain_surface, get_domains
    return [(key, f'{dst}{DOMAIN_SEPARATOR}{d["id"]}')
            for d in get_domains(src) if (key := domain_surface(src, d.get('id'))) != src]


def born_declaration(label: str, facet: str):
    """Facette DÉCLARÉE d'une app créée DE ZÉRO (`app_sandbox create --from-manifest`), telle que
    son manifeste la portait, ou None.

    Le pendant de `twin_source` pour une app SANS source : une jumelle emprunte les déclarations
    de son app source ; une app née d'un manifeste n'a que le manifeste. Les registres indexés par
    nom d'app (`APP_MODES`, `PROMPT_TARGETS`…) ne la connaissent pas — ce sont leurs ACCESSEURS qui
    lisent ici, comme ils lisent `twin_source` (règle de la docstring ci-dessus). Les facettes sont
    stockées au registre à la création : ce module reste pur (aucun import de la couche manifestes).
    """
    for e in load_registry():
        if e.get('label') == label and not e.get('generated_from'):
            return (e.get('declarations') or {}).get(facet)
    return None


#: Le VRAI registre, retenu à l'import : un test peut rediriger `REGISTRY_PATH`, jamais l'écrire.
_REAL_REGISTRY_PATH = REGISTRY_PATH


def save_registry(entries: list) -> None:
    """Réécrit le registre. ⚠ Jamais le VRAI pendant `manage.py test` (2026-11-02, vécu) : un test qui
    simulait la LECTURE du registre sans son ÉCRITURE a fait écrire ses entrées témoins par
    `record_contributor` dans `wama/sandbox_apps.json` — le registre réel, non versionné, a été
    remplacé par deux lignes de test (restauré depuis une copie). Même règle que `media_guard` :
    ce qu'un test ne doit pas toucher refuse, au lieu de compter sur chaque test."""
    from wama.common.services.runtime_side import running_tests
    if running_tests() and Path(REGISTRY_PATH).resolve() == Path(_REAL_REGISTRY_PATH).resolve():
        raise PermissionError("le registre réel des bacs à sable ne s'écrit pas pendant les tests : "
                              "simuler `save_registry`, ou rediriger `REGISTRY_PATH`")
    # Écrit à côté puis REMPLACE d'un geste : un processus qui démarre pendant l'écriture lit
    # l'ancien registre ou le nouveau, jamais un fichier à moitié écrit.
    partial = REGISTRY_PATH.with_name(REGISTRY_PATH.name + '.part')
    partial.write_text(json.dumps(entries, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    os.replace(partial, REGISTRY_PATH)


# ── Les DÉVELOPPEURS d'une app du bac à sable (2026-11-02, décision de Fabien) ────────────────
# *« La génération d'une application par le système (l'assistant par exemple), demandée par un
# utilisateur développeur, doit porter le nom du ou des développeurs concernés. Si plusieurs
# utilisateurs participent à la génération d'une application, l'ensemble des utilisateurs doit
# apparaître. »* `created_by` reste le premier ; `contributors` porte les suivants, dans l'ordre
# où ils ont pris part. La règle d'accès (`accounts.app_access`) et « À propos » les lisent ici.

def entry_contributors(entry: dict) -> list:
    """Les développeurs d'une entrée du registre, sans doublon, le créateur d'abord."""
    names = [entry.get('created_by') or ''] + list(entry.get('contributors') or [])
    return list(dict.fromkeys(n for n in names if n))


def entry_credits(entry: dict) -> list:
    """Tous ceux qui ont pris part à l'app : ses développeurs, puis ceux qui y ont travaillé par un PARTAGE en
    collaboration (`collaborators`, 2026-12-30). Être nommé là n'ouvre rien : leur droit est le partage, et part avec lui."""
    return list(dict.fromkeys([*entry_contributors(entry), *(entry.get('collaborators') or [])]))


def app_contributors(label: str) -> list:
    """Ceux qui ont pris part à l'app `label` — [] : app d'opérateur (ligne de commande) ou inconnue."""
    return next((entry_credits(e) for e in load_registry() if e.get('label') == label), [])


def own_versions() -> dict:
    """`{label: app d'origine}` des apps du bac à sable nées comme la VERSION d'une personne, d'une app qu'on lui
    partageait en modification (`app_sandbox fork`, 2026-12-30)."""
    return {e['label']: e['fork_of'] for e in load_registry() if isinstance(e, dict) and e.get('label') and e.get('fork_of')}


def version_of(username: str, app: str) -> str:
    """La version de l'app `app` que `username` possède déjà, '' s'il n'en a pas : une par personne et par app."""
    return next((e['label'] for e in load_registry() if isinstance(e, dict) and e.get('fork_of') == app
                 and username and username in entry_contributors(e)), '')


def own_version_entry(src: str, label: str, owner: str, rename) -> dict:
    """L'entrée de registre de la version `label` que `owner` se fait de l'app `src` : ce que l'originale déclare (née
    d'une app ou d'un manifeste, ce qui y est généré), re-nommé par `rename` (la règle de la copie du code), sans ses
    développeurs. Une app de WAMA n'a pas d'entrée : sa version est une jumelle."""
    from datetime import datetime, timezone
    source = next((e for e in load_registry() if e.get('label') == src), None)
    kept = {} if source is None else {k: source[k] for k in (
        'generated_from', 'from_manifest', 'catalog', 'declarations', 'substituted', 'glue_holes', 'stage') if k in source}
    entry = json.loads(rename(json.dumps(kept, ensure_ascii=False))) if kept else {'generated_from': src, 'stage': 'S1-temoin'}
    return {**entry, 'label': label, 'fork_of': src, 'created_by': owner,
            'created': datetime.now(timezone.utc).isoformat(timespec='seconds')}


def record_contributor(label: str, username: str, shared: bool = False) -> bool:
    """`username` prend part à l'app `label` : il rejoint ses développeurs (le premier devient son
    créateur), ou ses collaborateurs s'il y travaille par un partage (`shared`). Le registre est RELU à
    l'instant et seule cette entrée change — la règle de `app_sandbox._save_entry`. Rend True si quelque
    chose a changé."""
    if not username:
        return False
    entries = load_registry()
    entry = next((e for e in entries if e.get('label') == label), None)
    if entry is None or username in (entry_credits(entry) if shared else entry_contributors(entry)):
        return False
    if shared:
        entry['collaborators'] = [*(entry.get('collaborators') or []), username]
    elif not entry.get('created_by'):
        entry['created_by'] = username
    else:
        entry['contributors'] = list(entry.get('contributors') or []) + [username]
    save_registry(entries)
    return True


def apps_developed_by(username: str) -> list:
    """Les apps du bac à sable dont `username` est l'un des développeurs."""
    return [e['label'] for e in load_registry()
            if isinstance(e, dict) and e.get('label') and username and username in entry_contributors(e)]


def replace_contributor(username: str, heir: str = '', develops: bool = True, only: str = '') -> list:
    """Le compte `username` est supprimé : `heir` prend sa place parmi les développeurs de ses apps, sinon elles
    restent à ses co-développeurs, à défaut aux administrateurs. `develops=False` : l'héritier n'est pas développeur, il
    ne reçoit que les VERSIONS que ce compte s'était faites d'apps partagées (`own_versions`). Le nom ne peut pas rester :
    qui reprendrait un jour cet identifiant deviendrait le créateur d'apps qu'il n'a jamais vues. `only` : cette app seule (la revue
    d'un compte supprimé les décide une à une). Rend les apps concernées."""
    entries, changed = load_registry(), []
    for entry in entries:
        if not isinstance(entry, dict) or not username or username not in entry_credits(entry):
            continue
        if only and entry.get('label') != only:
            continue
        if username in (entry.get('collaborators') or []):
            entry['collaborators'] = [name for name in entry['collaborators'] if name != username]
        if username not in entry_contributors(entry):
            changed.append(entry['label'])
            continue
        taking = heir if develops or entry.get('fork_of') else ''
        names = [taking if name == username else name for name in entry_contributors(entry)]
        names = list(dict.fromkeys(name for name in names if name))
        entry['created_by'], entry['contributors'] = (names[0] if names else ''), names[1:]
        changed.append(entry['label'])
    if changed:
        save_registry(entries)
    return changed


def sandbox_labels() -> list:
    """Labels des jumelles dont le PACKAGE existe réellement (garde anti-registre orphelin :
    une entrée sans package casserait le boot Django entier au chargement d'INSTALLED_APPS)."""
    base = Path(__file__).resolve().parent.parent
    return [e['label'] for e in load_registry()
            if LABEL_RE.match(e.get('label', '')) and (base / e['label'] / 'apps.py').exists()]


def is_test_module(rel_parts) -> bool:
    """Le fichier (chemin RELATIF au paquet, en parties) est-il un module de TEST ?
    `tests.py`, `tests_*.py`, `test_*.py`, ou tout fichier sous un dossier `tests/`.

    Ce que portent les tests COPIÉS d'une jumelle (Fabien, 2026-10-07) : les tests propres de
    l'app ORIGINALE sont l'oracle de son comportement spécifique — ils MESURENT la convergence
    (`app_sandbox converge`), ils ne jugent pas une substitution (ils visent la glu par ses noms
    PRIVÉS, qu'une régénération n'a pas à reproduire) et ne gardent pas la suite complète (une
    jumelle en convergence y serait une distance, pas une régression)."""
    parts = list(rel_parts)
    if not parts:
        return False
    name = parts[-1]
    return ('tests' in parts[:-1] or name == 'tests.py'
            or (name.endswith('.py') and name.startswith(('tests_', 'test_'))))


def is_copied_twin_test(module_name: str, labels=None) -> bool:
    """Le module de test `module_name` (`wama.<jumelle>.tests_x`) est-il un test COPIÉ d'une
    jumelle ? Consommé par le lanceur de tests : la découverte complète les écarte."""
    parts = (module_name or '').split('.')
    if len(parts) < 3 or parts[0] != 'wama':
        return False
    labels = sandbox_labels() if labels is None else labels
    return parts[1] in labels and is_test_module([*parts[2:-1], parts[-1] + '.py'])


def twins_with_copied_views() -> set:
    """Labels des jumelles dont les VUES sont une COPIE figée de l'app source (non régénérées).

    Elles ne suivent pas le code réel par construction : un contrat qui les exigerait reviendrait
    à éditer une copie à la main. Les contrats génériques (suppression, parcours des adresses) les
    écartent donc — nommé ici le 2026-09-22 pour que les deux ne recopient pas la même règle.
    """
    # Le VERDICT fait foi, pas la présence de la clé : une substitution qui a échoué
    # (`revert`, `reverted-manuel`, `reverted-couple`) laisse la COPIE en place — imager_01
    # (22/09) était compté « généré » sur une clé `views: reverted-couple`, et le contrat de
    # suppression tombait sur sa copie du 05/09 (`find_member_batch`, retiré le 15/09).
    # Une app NÉE d'un manifeste (`from_manifest`) n'a rien d'une copie : ses vues sont écrites par le
    # générateur dès la naissance, et une régénération refusée rend cette version-là (2026-12-26 : la
    # première née sans régénération échappait à tous les contrats génériques).
    return {e['label'] for e in load_registry()
            if not e.get('from_manifest') and ((e.get('substituted') or {}).get('views') or {}).get('verdict') != 'ok'}


def sandbox_installed_apps() -> list:
    """Entrées INSTALLED_APPS des jumelles (consommé par settings.py, une fois au démarrage).

    Une ligne du registre sans paquet est écartée (garde de `sandbox_labels`) — et DITE ici :
    un registre remplacé par des lignes étrangères (vécu le 2026-11-02, deux lignes de test)
    faisait démarrer le serveur sans aucune jumelle, sans une ligne de journal."""
    labels = sandbox_labels()
    dropped = [e.get('label') for e in load_registry()
               if isinstance(e, dict) and e.get('label') not in labels]
    if dropped:
        import logging
        logging.getLogger('wama.sandbox').warning(
            "Jumelle(s) du registre sans paquet, non chargée(s) : %s", ', '.join(map(str, dropped)))
    return [f'wama.{label}' for label in labels]


def sandbox_urlpatterns():
    """URLconfs des jumelles — préfixe = label (underscore assumé : `/converter_01/` — le
    segment premier résout directement le gating, sans entrer dans PATH_APP_MAP ; piège du
    tiret mesuré sur model-manager, audit P2 17/08)."""
    from django.urls import include, path
    pats = []
    for label in sandbox_labels():
        try:
            pats.append(path(f'{label}/', include((f'wama.{label}.urls', label),
                                                  namespace=label)))
        except Exception:
            # Une jumelle au urls.py cassé ne doit pas tuer le routing GLOBAL — mais jamais en
            # silence (2026-10-12) : `avatarizer_01`, laissée à mi-substitution le 07/10, a
            # disparu du menu cinq jours sans une ligne de journal.
            import logging
            logging.getLogger('wama.sandbox').warning(
                "Jumelle '%s' non routée — son urls.py ne s'importe pas", label, exc_info=True)
            continue
    return pats


def inject_sandbox_access(default_app_access: dict, app_group: dict) -> None:
    """Gating DEV-ONLY des jumelles (contrat marche S §3) + groupe d'affichage dédié."""
    for label in sandbox_labels():
        default_app_access.setdefault(
            label, {'roles': ['ingenierie'], 'min_tier': 'developpeur'})
        app_group.setdefault(label, 'Bac à sable')


#: Le badge accolé au label d'une app du bac à sable dans le catalogue — posé ici, retiré par
#: ceux qui la nomment autrement (menu : sous l'en-tête de son groupe ; « À propos » : par sa
#: ligne d'origine).
SANDBOX_BADGE = ' ⚠ BAC À SABLE'


def inject_sandbox_catalog(app_catalog: dict) -> None:
    """Entrées APP_CATALOG des jumelles : CLONE de l'app source (mêmes conventions — la
    jumelle témoin EST le même code) + marqueurs `sandbox`/`generated_from` + badge dans le
    label + url_name re-namespacé. Les consommateurs de conformité EXCLUENT `sandbox`."""
    import copy
    for entry in load_registry():
        label, src = entry.get('label'), entry.get('generated_from')
        if not label or label in app_catalog or label not in sandbox_labels():
            continue
        # App créée DE ZÉRO depuis un manifeste (`app_sandbox create --from-manifest`) : pas de
        # source à cloner — son entrée a été calculée à la création, depuis les facettes
        # identity/ports/capabilities du manifeste, et stockée au registre. Relue telle quelle :
        # ce module reste pur (aucun import de la couche manifestes au boot).
        if not src and entry.get('catalog'):
            born = dict(entry['catalog'])
            born['label'] = born.get('label', label) + SANDBOX_BADGE
            born['sandbox'] = True
            born['generated_from'] = ''
            born['from_manifest'] = entry.get('from_manifest', '')
            born['generation_run'] = entry.get('created', '')
            app_catalog[label] = born
            continue
        if src not in app_catalog:
            continue
        clone = copy.deepcopy(app_catalog[src])
        clone['label'] = clone.get('label', src) + SANDBOX_BADGE
        clone['sandbox'] = True
        clone['generated_from'] = src
        clone['generation_run'] = entry.get('created', '')
        url_name = clone.get('url_name', f'{src}:index')
        clone['url_name'] = f"{label}:{url_name.split(':', 1)[-1]}"
        app_catalog[label] = clone


#: L'ORIGINE d'une app du catalogue (2026-11-18) : une app de WAMA, la JUMELLE d'une app de WAMA
#: (`generated_from`), ou une app du bac à sable NÉE D'UN MANIFESTE (`from_manifest` : le Writer, le
#: Translator). Trois natures que Fabien distingue (« les 10 apps originelles, les 10 jumelles et
#: 2 apps en construction ») — lues sur l'entrée que `inject_sandbox_catalog` pose, jamais sur le
#: nom (`_NN`).
ORIGIN_WAMA, ORIGIN_TWIN, ORIGIN_BORN = 'wama', 'twin', 'born'


def creation_choices() -> dict:
    """D'où une app peut naître au bac à sable (`app_sandbox create`) : `{apps, manifests}` — une app en service dont
    faire la jumelle ; un manifeste d'app, brouillon du corpus ou dernière proposition du rôle `app` pour une app qui
    n'existe pas encore. La garde reste celle de l'outil (`dev_tools.sandbox_manifest`)."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.manifests.codegen.pipeline_decl import DRAFTS_DIR
    from wama.common.services.backend_proposals import outputs_dir
    base = Path(__file__).resolve().parent.parent.parent
    files = [*sorted((base / DRAFTS_DIR).glob('*.json')),
             *sorted(outputs_dir().glob('app_*.manifest.json'), key=lambda p: p.stat().st_mtime)]
    known = set(APP_CATALOG) | {manifest_key(entry['label']) for entry in load_registry() if entry.get('label')}
    found = {}
    for path in files:
        try:
            said = json.loads(path.read_text(encoding='utf-8'))
            key = said['key']
        except (OSError, ValueError, KeyError, TypeError):
            continue                                             # un brouillon illisible n'est pas proposé
        if key not in known:
            found[key] = {'path': path.resolve().relative_to(base).as_posix(), 'label': said.get('name') or key}
    return {'apps': [{'app': app, 'label': APP_CATALOG[app]['label']} for app in non_sandbox_apps(APP_CATALOG)],
            'manifests': list(found.values())}


def app_origin(spec) -> str:
    """L'origine d'une entrée d'`APP_CATALOG` (`ORIGIN_*`), '' pour une entrée du bac à sable qui
    ne déclare ni source ni manifeste. UNE règle : `non_sandbox_apps` et `born_apps` la lisent."""
    spec = spec or {}
    if not spec.get('sandbox'):
        return ORIGIN_WAMA
    if spec.get('generated_from'):
        return ORIGIN_TWIN
    return ORIGIN_BORN if spec.get('from_manifest') else ''


def non_sandbox_apps(app_catalog: dict) -> list:
    """Apps RÉELLES du catalogue (les jumelles sont exclues de la grille de conformité :
    on ne mesure pas un bac à sable, on le COMPARE à sa source)."""
    return sorted(k for k, v in app_catalog.items() if app_origin(v) == ORIGIN_WAMA)


def born_apps(app_catalog: dict) -> list:
    """Apps du bac à sable NÉES D'UN MANIFESTE (sans source) — à la différence d'une jumelle, elles
    ne doublent aucune app réelle : ce qu'elles font, aucune autre ne le fait (le Writer)."""
    return sorted(k for k, v in app_catalog.items() if app_origin(v) == ORIGIN_BORN)
