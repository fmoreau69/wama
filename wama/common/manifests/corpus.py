"""Le corpus de manifestes SUIT le registre à chaud — une seule porte (2026-10-12).

Trois gestes réécrivent un manifeste du corpus (`manifests/`, VERSIONNÉ) pendant que WAMA tourne :
l'installation (`provenance.apply_identity`), la validation d'une proposition de rôle
(`proposals.apply`) et la désinstallation (`model_installer.forget_in_corpus`). Chacun appelait
`manifest_export` à sa façon ; une base de TEST les rejoue sur des clés qui existent au vrai
corpus (`synthesizer:bark`) et aurait réécrit ou effacé un fichier versionné. Le runner de tests
coupe la porte (`MANIFEST_CORPUS_SYNC = False`, `wama/common/runners.py`), comme il redirige
`MEDIA_ROOT` : la protection appartient au HARNAIS, pas à la mémoire de chaque test.

On passe par la commande plutôt que de réécrire la règle de nommage du corpus (`_nom_fichier`) :
une seconde graphie rendrait le glob inverse faux. La commande décide aussi du RETRAIT (modèle
désinstallé ou hors catalogue, `_gone_model_keys`).

Et la LECTURE du corpus (2026-11-17) : `corpus_folder(kind)` et `corpus_manifests(kind)` lisent le
dossier d'un kind à la table de l'export (`manifest_export.DOSSIERS`) — chaque lecteur réécrivait
`manifests/libraries` et sa boucle de lecture (le socle, les moteurs vendorisés, les clés semées).
"""
from django.conf import settings

#: Ce que rend la porte quand le harnais l'a coupée.
SWITCHED_OFF = 'coupé'


def follow(key: str, kind: str = 'model', lifted: tuple = ()) -> str:
    """Réexporte `key` au corpus — l'écrit, le réécrit ou le retire selon le registre.

    Un MODÈLE entraîne les apps concernées (2026-11-02, Fabien : « c'est en double sens, une
    correction des applications doit être projetée dans le manifeste aussi ») : celles dont le
    manifeste le cite ou doit le citer (`follow_apps`). Jusque-là, désinstaller olmOCR v1
    retirait son manifeste et laissait celui du Reader le requérir. En TÂCHE DE FOND, après la
    validation de la transaction : le bouton de désinstallation attend sa réponse, et relire les
    apps prend une dizaine de secondes (mesuré : 8,7 s pour les trouver, plus une minute à froid
    pour la première extraction) — le motif de `cloud_models.refresh_key`.

    Rend `'écrit'`, ou `SWITCHED_OFF` si `settings.MANIFEST_CORPUS_SYNC` est faux. Lève comme
    la commande : l'appelant garde sa politique d'échec (le corpus est un miroir, il se rattrape
    au prochain export complet).

    `lifted` : les faits que le geste appelant LÈVE (une exclusion, 2026-11-11) — leur disparition
    du manifeste est voulue ; toute autre perte reste refusée par la garde (`manifests/losses.py`)."""
    if not getattr(settings, 'MANIFEST_CORPUS_SYNC', True):
        return SWITCHED_OFF
    from wama.common.management.commands.manifest_export import AUTHORED
    if kind in AUTHORED:
        return follow_authored(key, kind)
    if kind == 'library':
        written = follow_measured_library(key)
        if written:
            return written
        # Une librairie VALIDÉE mais pas encore INSTALLÉE : l'extraction lit le paquet, donc ne trouve rien. L'export
        # n'écrivait aucun fichier et cette porte répondait « écrit » (2026-12-27, trimesh et PyMCubes).
        from .builtin.library import extract_library
        validated = system_manifest('library', key)
        if validated is not None and extract_library(key) is None:
            return write_library(validated)
    from django.core.management import call_command
    call_command('manifest_export', key, kind=kind, verbosity=0,
                 **({'lifted': list(lifted)} if lifted else {}))
    if kind == 'model':
        from django.db import transaction
        from wama.model_manager.tasks import follow_apps_in_corpus_task
        transaction.on_commit(lambda: follow_apps_in_corpus_task.delay(key))
    return 'écrit'


#: Les champs de `source` qui nomment un COMPTE (posés par la promotion) : gardés au magasin, jamais
#: écrits au corpus, publié avec le dépôt.
ACCOUNT_FIELDS = ('proposed_by', 'promoted_by')


def system_manifest(kind: str, key: str, validated: bool = False):
    """Le manifeste `kind:key` du MAGASIN quand il appartient au SYSTÈME, sous la forme du corpus —
    ou None. La lecture commune des gestes qui partent du magasin et non d'une extraction : le corpus
    d'un kind autoré (`follow_authored`), celui d'une librairie aux faits mesurés
    (`follow_measured_library`), et la référence `requires` vers un manifeste validé que rien ne sait
    encore extraire (`ingest.resolve_requires`). Ils la refaisaient chacun (relecteur neuf, 2026-12-24).

    La forme : sans `owner` (celle des fichiers écrits à la main), sans portée vide (le magasin les
    pose, l'export non), et sans les comptes nommés à la promotion (`source.proposed_by`,
    `promoted_by`, `ingest.promote`) — le DÉPÔT est public, rien de l'annuaire n'y entre.
    `validated` : une proposition encore EN ATTENTE (`promotion_requested_at`) ne compte pas."""
    from wama.common.models import Manifest
    from wama.common.manifests.ownership import is_system
    rows = Manifest.objects.filter(manifest_kind=kind, key=key)
    if validated:
        rows = rows.filter(promotion_requested_at__isnull=True)
    row = rows.first()
    manifest = row.as_manifest() if row is not None else None
    if manifest is None or not is_system(manifest):
        return None
    manifest.pop('owner', None)
    for scope in ('scope_org_unit', 'scope_project'):
        if manifest.get(scope) is None:
            manifest.pop(scope, None)
    manifest['source'] = {k: v for k, v in (manifest.get('source') or {}).items()
                          if k not in ACCOUNT_FIELDS}
    return manifest


def follow_authored(key: str, kind: str) -> str:
    """Le corpus d'un kind AUTORÉ (un jeu de données) suit son magasin : le manifeste promu au
    SYSTÈME y est écrit, sous sa clé (2026-12-05, registre `datasets` mixte). Rien d'extrait ici —
    le manifeste du magasin est l'origine. Un manifeste qui a encore un auteur n'entre jamais au
    corpus, publié avec le dépôt ; un fichier n'est jamais RETIRÉ par ce geste (décision humaine).
    Rend `'écrit'`, `'inchangé'` ou `'hors corpus'`."""
    import json
    manifest = system_manifest(kind, key)
    if manifest is None:
        return 'hors corpus'
    return _write(kind, key, json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')


def follow_measured_library(key: str) -> str:
    """Le corpus d'une librairie pip dont le manifeste validé porte ce que l'extraction ne sait pas
    lire — `constraints` ou `install.environments`, MESURÉS par le rôle `librarian`
    (`write_settled_install`, qui le rend autoré) — suit son magasin : écrit sous la forme de
    l'export, en manifeste AUTORÉ, que `extract_library` relira ensuite. Rend `'écrit'`,
    `'inchangé'`, ou '' quand l'export reste le bon geste (rien de mesuré, vendorisée, pas au système).

    Le manque vécu le 2026-12-15 (clearvoice) : la proposition entre au magasin sous la source
    `proposal` (`proposals.propose`), et l'export, au moment de « Valider », RÉEXTRAYAIT le paquet —
    absent tant qu'il n'est pas installé, et sans ses contraintes une fois installé : `no_deps` et
    `unmet_requirements` validés par un administrateur n'atteignaient jamais le corpus."""
    manifest = system_manifest('library', key)
    if manifest is None:
        return ''
    body = manifest.get('body') or {}
    install = body.get('install') or {}
    if install.get('vendor') or not (body.get('constraints') or install.get('environments')):
        return ''
    manifest['source'] = {**manifest['source'], 'type': 'authored'}
    return write_library(manifest)


def corpus_text(manifest: dict) -> str:
    """Le texte d'un manifeste EXPORTÉ au corpus : clés triées, indentation stable — le diff git
    reflète un changement de contenu, jamais un réordonnancement de dict (`manifest_export`)."""
    import json
    return json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True, default=str) + '\n'


def write_library(manifest: dict) -> str:
    """Écrit au corpus le manifeste `library` qu'un geste de la route vient de PROJETER au registre
    (une mise à jour validée, `library_updates`, 2026-12-08) : sous la forme de l'export, au fichier
    que lit `builtin.library.corpus_manifest`. L'export ne le peut pas : il relit le fichier d'une
    librairie autorée, et le paquet INSTALLÉ d'une librairie extraite — l'ancienne version, tant que
    l'installation n'a pas eu lieu. Rend `'écrit'`, `'inchangé'` ou `SWITCHED_OFF` (harnais de tests)."""
    if not getattr(settings, 'MANIFEST_CORPUS_SYNC', True):
        return SWITCHED_OFF
    return _write('library', manifest['key'], corpus_text(manifest))


def _write(kind: str, key: str, text: str) -> str:
    """Écrit `text` au fichier de `key` dans le corpus de `kind` — jamais hors de son dossier, jamais
    par-dessus un fichier qui ne diffère que par la casse."""
    folder = corpus_folder(kind)
    path = folder / f'{key}.json'
    if path.resolve().parent != folder.resolve():   # une clé admet `/` et `.` : jamais hors du dossier
        raise ValueError(f"clé {key!r} : hors du dossier du corpus")
    # Le dossier vit sur un disque qui ne distingue pas la casse (NTFS, `/mnt/d`) : `Cle.json`
    # écraserait `cle.json`, un autre jeu.
    if folder.is_dir() and any(p.name != path.name and p.name.lower() == path.name.lower()
                               for p in folder.iterdir()):
        raise ValueError(f"clé {key!r} : un autre fichier du corpus ne diffère que par la casse")
    if path.is_file() and path.read_text(encoding='utf-8') == text:
        return 'inchangé'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding='utf-8', newline='\n')
    return 'écrit'


def follow_apps(model_key: str) -> list:
    """Réexporte les manifestes des apps concernées par `model_key` (`apps_concerned`) ; rend
    leurs identifiants. La porte reste celle-ci : coupée par le harnais de tests comme `follow`."""
    if not getattr(settings, 'MANIFEST_CORPUS_SYNC', True):
        return []
    from django.core.management import call_command
    apps = apps_concerned(model_key)
    for app_id in apps:
        call_command('manifest_export', app_id, kind='app', verbosity=0)
    return apps


def corpus_folder(kind: str):
    """Le dossier du corpus d'un kind, lu à la table de l'export (`manifest_export.DOSSIERS`, le
    domicile de la correspondance kind → dossier ; `AUTHORED` pour un kind que rien n'exporte) —
    jamais un chemin réécrit par chaque lecteur."""
    from pathlib import Path

    from wama.common.management.commands.manifest_export import AUTHORED, DOSSIERS
    return Path(settings.BASE_DIR) / {**DOSSIERS, **AUTHORED}[kind]


def corpus_manifests(kind: str):
    """Chaque manifeste LISIBLE du corpus d'un kind, par ordre de nom : `(chemin, manifeste)`. Un
    fichier illisible ou un JSON invalide est sauté — l'export et sa garde le disent, pas un
    lecteur."""
    import json
    folder = corpus_folder(kind)
    for path in sorted(folder.glob('*.json')) if folder.is_dir() else ():
        try:
            yield path, json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue


def app_manifest(app_id: str):
    """Le manifeste qui DÉCLARE l'app `app_id`, ou None si WAMA ne la connaît pas : celui d'où elle est
    née (bac à sable), sinon celui du corpus (la source, pour une jumelle), sinon son extraction. Le
    marcheur d'app ne lisait que le corpus : une app née d'un manifeste n'avait aucune route vers ce
    qu'elle requiert. Il y lit ses `requires` ET ses selects de modèle (ses besoins)."""
    import json
    from pathlib import Path

    from wama.common.manifests.builtin.app import extract_app
    from wama.common.sandbox import declaring_app, load_registry
    entry = next((e for e in load_registry() if e.get('label') == app_id), {})
    declared = declaring_app(app_id)
    for path in (entry.get('from_manifest'), corpus_folder('app') / f'{declared}.json'):
        if not path:
            continue
        try:
            manifest = json.loads((Path(settings.BASE_DIR) / path).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        return manifest
    return extract_app(app_id)


def apps_offering(model_key: str) -> list:
    """Les apps RÉELLES qui TIRENT `model_key` aujourd'hui — la facette `models` de leur manifeste
    à l'extraction (`builtin.app._models`). Lu par `apps_concerned` (le corpus à tenir d'accord) et
    par la route d'un modèle (`tool_api.model_route`, l'étape « proposé par une app »)."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.manifests.builtin.app import _models
    from wama.common.sandbox import non_sandbox_apps
    return [app_id for app_id in non_sandbox_apps(APP_CATALOG)
            if model_key in ((_models(app_id) or {}).get('catalog_keys') or [])]


def apps_concerned(model_key: str) -> list:
    """Les apps RÉELLES dont le manifeste cite `model_key` au corpus (il faut l'en retirer) ou le
    citerait à l'extraction (il faut l'y ajouter — `apps_offering`).
    Une jumelle du bac à sable n'entre jamais au corpus (`manifest_export`)."""
    import json
    from pathlib import Path

    from wama.common.app_registry import APP_CATALOG
    from wama.common.management.commands.manifest_export import DOSSIERS, _nom_fichier
    from wama.common.sandbox import non_sandbox_apps

    folder = Path(settings.BASE_DIR) / DOSSIERS['app']
    offering = set(apps_offering(model_key))
    out = []
    for app_id in non_sandbox_apps(APP_CATALOG):
        path = folder / f"{_nom_fichier(app_id)}.json"
        try:
            cited = {r.get('key') for r in json.loads(path.read_text(encoding='utf-8'))
                     .get('requires') or [] if isinstance(r, dict) and r.get('kind') == 'model'}
        except (OSError, ValueError):
            cited = set()
        if model_key in cited or app_id in offering:
            out.append(app_id)
    return out
