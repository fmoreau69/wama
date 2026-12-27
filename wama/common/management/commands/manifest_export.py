"""
Exporte les manifestes d'app en fichiers — le CORPUS d'exemples de référence.

But (cadré par Fabien, 2026-08-02) : disposer d'exemples réels et valides de manifestes, à
partir desquels **wama-dev-ai traduira des projets GitHub en manifestes WAMA**. Ce sont donc
des supports d'apprentissage : un manifeste invalide exporté enseignerait une erreur, la
commande REFUSE de l'écrire.

  python manage.py manifest_export                  # les 10 apps → manifests/apps/
                                                    #  + libraries déjà semées → manifests/libraries/
                                                    #  + modèles cités par les requires → manifests/models/
  python manage.py manifest_export transcriber      # une seule app
  python manage.py manifest_export --kind library faster-whisper   # SEMER une library au corpus
  python manage.py manifest_export --kind function                 # TOUT le FUNCTION_CATALOG → manifests/functions/
  python manage.py manifest_export --check          # n'écrit rien ; sort en erreur si périmé
  python manage.py manifest_export --check --kind function         # idem, fonctions seules
  python manage.py manifest_export --kind pipeline                 # pipelines DÉCLARÉS EN CODE → manifests/pipelines/

Fonctions (2026-09-05, demande Fabien « voir si toute la chaîne manifeste → registre →
utilisation tient ») : le kind `function` existait (extract/validate/write-back borné à
`binding=user`) mais n'était JAMAIS exporté — le corpus n'avait que apps/libraries/models.
Exportées par ÉNUMÉRATION du `FUNCTION_CATALOG` (fonctions SYSTÈME, `pure` + `app`) ; les
`UserFunction` (binding `user`, données en base, scopées) ne sont pas un corpus d'exemples et
ne s'exportent JAMAIS, même à la clé explicite (règle « système seul » ci-dessous). Sans clé : `--kind function` n'exporte QUE les fonctions
— c'est le seul mode qui ne touche pas aux libraries, donc le seul sûr depuis venv_win (cf. ⚠
ENVIRONNEMENT ci-dessous) ; l'export complet (sans `--kind`) les inclut désormais aussi.

Libraries (SPEC §7.4-3) : le semis est EXPLICITE (`--kind library <clé>`) — aucun critère de
sélection inventé ; sans clé, la commande rafraîchit/contrôle ce qui a déjà été semé.

Modèles (micro-marche pré-B, actée 2026-08-12) : exportés par DÉRIVATION — les modèles cités
par les `requires` des apps (composition `app → model`), plus le refresh des déjà exportés.
L'export fichier sert la REVUE HUMAINE et le few-shot du rôle codegen ; la mécanique de
composition, elle, résout les requires par EXTRACTION LIVE (elle ne lit pas ces fichiers).
Les clés modèle portent un `:` (`transcriber:whisper`) interdit dans un nom de fichier
Windows → nom assaini `transcriber__whisper.json` (réversible au glob).

Le corpus est un artefact DÉRIVÉ mais VERSIONNÉ : le `git diff` du corpus est la revue de ce
qui change dans la surface déclarée d'une app. `--check` permet de refuser un commit qui
modifie un registre sans régénérer le corpus.

SEUL UN ÉLÉMENT SYSTÈME ENTRE AU CORPUS (2026-10-18, `ROADMAP §29`, écart 3) : le corpus est
publié avec le dépôt PUBLIC, et l'installation le réécrit à chaud (`manifests/corpus.py`). Un
manifeste qui a un PROPRIÉTAIRE est refusé, `--force` compris, qu'il soit extrait ou autoré. La
règle existait déjà par morceaux (pipelines du canvas jamais exportés, fonctions d'utilisateur à
la clé seule) ; elle vaut désormais pour tous les kinds. Un brouillon système (sans propriétaire,
privé, `manifests/app_drafts/`) reste admis : il est au projet.

⚠ ENVIRONNEMENT (vécu 2026-08-26) : les manifestes LIBRARY s'extraient des métadonnées pip
du venv COURANT — les régénérer depuis venv_win a écrit transformers 5.12.1 (la dérive
connue de venv_win) et un torch amputé de ses paquets nvidia (wheel Windows). La référence
des libraries est venv_linux (WSL2) : ne les régénérer QUE depuis là. Les manifestes MODEL
(extraits du catalogue en base) et APP (registres) sont insensibles au venv.
"""
import json
from pathlib import Path

from django.core.management.base import BaseCommand

DOSSIERS = {'app': 'manifests/apps', 'library': 'manifests/libraries',
            'model': 'manifests/models', 'function': 'manifests/functions',
            'pipeline': 'manifests/pipelines'}

#: Les dossiers des kinds AUTORÉS : le manifeste est l'origine, rien ne s'y exporte. Hors de
#: `DOSSIERS`, qui dit ce que cette commande RÉGÉNÈRE — la passe « manifestes autorés » ci-dessous
#: les relit. Lu par les lecteurs du corpus (`corpus.corpus_folder`).
AUTHORED = {'dataset': 'manifests/datasets'}


def _pipeline_keys() -> list:
    """Clés des pipelines DÉCLARÉS EN CODE (`register_pipeline_source`, ex. `cam_analyzer`).
    Les pipelines du canvas (StudioPipeline, clé = pk) sont PRIVÉS : jamais au corpus."""
    from wama.common.manifests.builtin.pipeline import registered_pipeline_keys
    from wama.common.sandbox import sandbox_labels
    twins = set(sandbox_labels())
    return [k for k in registered_pipeline_keys() if k not in twins]


def _is_twin_function(spec, twins: set) -> bool:
    """Une fonction d'une JUMELLE du bac à sable (2026-10-05 : `writer_01.write`, née de
    `function_specs.py` généré) — le corpus versionne les apps RÉELLES, jamais un bac à sable,
    comme `non_sandbox_apps` le fait pour le kind `app`. L'app se lit par `spec_app`, la même
    lecture que le monde et l'accès de la fonction."""
    from wama.common.catalog.function_catalog import spec_app
    return spec_app(spec) in twins


def _function_keys() -> list:
    """Clés des fonctions SYSTÈME du catalogue code (pure + app), triées.

    `load_all()` parcourt les apps installées et importe leur module déclarant — c'est la
    même énumération que `/model-manager/functions/` : ce que la page montre, le corpus l'a.
    """
    from wama.common.catalog.function_catalog import load_all, FUNCTION_CATALOG
    try:
        load_all()
    except Exception:
        pass
    from wama.common.sandbox import sandbox_labels
    twins = set(sandbox_labels())
    return sorted(k for k, spec in FUNCTION_CATALOG.items() if not _is_twin_function(spec, twins))


def _model_keys() -> list:
    """Clés des modèles du catalogue à porter au corpus — ÉNUMÉRATION, comme les fonctions.

    Pourquoi (2026-09-19, chantier « source unique des capacités ») : les modèles n'entraient
    que par DÉRIVATION (cités par les `requires` d'une app) ∪ refresh des déjà semés. Un modèle
    qu'aucune app ne déclare n'avait donc jamais de manifeste : mesuré, **12 lignes cloud**
    (11 `anthropic:*` + `claude_code:default`) — exactement celles que la découverte cloud
    apporte sans app propriétaire.

    ⚠ Les lignes RETIRÉES sont exclues, et ce n'est pas un détail de propreté : `retire_unlisted`
    MARQUE (`is_available=False`) au lieu de supprimer, pour garder l'historique d'une ligne que
    la source ne liste plus. Deux résidus d'avant la normalisation des clés existaient
    (`albert:openai/gpt-oss-120b`, `albert:qwen3-coder-30b-A3b-instruct`) et c'est l'export de
    l'un d'eux qui, le 2026-09-18, a ÉCRASÉ un manifeste valide : sous Windows son nom de
    fichier ne différait que par la casse. *Exporter une ligne morte ne crée pas un fichier de
    plus, il peut en détruire un vivant.* Supprimés le 2026-10-22 par la route qui sait qu'un
    fournisseur a RENOMMÉ un modèle (`cloud_models.drop_renamed`, après vérification en direct
    chez Albert).

    Les modèles SYSTÈME seuls (2026-10-18, `ROADMAP §29` étape 3) : un modèle à son auteur n'est
    pas une cible du corpus, il n'est donc ni exporté ni compté « refusé » — sans quoi
    `--check` déclarerait le corpus périmé dès qu'un développeur installe un modèle privé. À la
    clé explicite, le refus reste dit (garde du `handle`).
    """
    from wama.model_manager.models import AIModel, uninstalled_q
    return sorted(AIModel.objects.filter(is_proposed=False, is_available=True, owner__isnull=True)
                  .exclude(uninstalled_q()).values_list('model_key', flat=True))


def _gone_model_keys(keys) -> set:
    """Celles de `keys` dont le modèle a QUITTÉ le catalogue : ligne désinstallée
    (`uninstalled_q`), ligne distante que son fournisseur ne liste plus (`unlisted_q`, décision de
    Fabien du 2026-12-02) ou plus de ligne du tout. Leur manifeste sort du corpus.

    Pourquoi (2026-10-11, décision de Fabien) : le refresh des « déjà semés » réécrivait le
    manifeste d'une ligne désinstallée — cinq OCR retirés le 11/10 y sont entrés le jour même,
    dont deux GGUF sans projecteur d'image, qui enseigneraient au few-shot une composition
    fausse (`role_utils.manifest_examples` pioche dans ce dossier). Et une clé sans ligne
    restait sur disque, signalée « extraction impossible » à chaque export, jamais retirée
    (`reader:glm-ocr`, sorti du corpus par décision, y était revenu).
    L'archive, c'est l'historique git : le manifeste retiré s'y relit avec sa date et sa raison.
    ⚠ Une ligne ÉCARTÉE (`is_available=False` + `exclusion`) n'est PAS concernée : elle existe,
    sa raison est une connaissance, son manifeste reste."""
    from wama.model_manager.models import AIModel, left_the_corpus_q
    keys = set(keys)
    present = set(AIModel.objects.filter(model_key__in=keys).values_list('model_key', flat=True))
    left = set(AIModel.objects.filter(left_the_corpus_q(), model_key__in=keys)
               .values_list('model_key', flat=True))
    return (keys - present) | left


def _kept_by_case(gone) -> dict:
    """`{clé en minuscules: clé}` des lignes du catalogue qui GARDENT leur manifeste — tout ce qui
    n'est pas dans `gone`, lignes écartées comprises."""
    from wama.model_manager.models import AIModel
    if not gone:
        return {}
    return {key.lower(): key
            for key in AIModel.objects.exclude(model_key__in=gone).values_list('model_key', flat=True)}


def _same_file(path, other) -> bool:
    """Deux noms, UN fichier — vrai sur un système insensible à la casse quand ils ne diffèrent que
    par elle. Sur un système sensible à la casse ce sont deux fichiers, et l'ancien se retire."""
    try:
        return other.exists() and path.samefile(other)
    except OSError:
        return False


def _cited_model_keys(manifest) -> set:
    """Les modèles qu'un manifeste CITE : ses `requires` de kind `model` (à toute profondeur) et
    les `catalog_keys` de sa facette `models` (`builtin.app._models`)."""
    cited = set()

    def walk(node):
        if isinstance(node, dict):
            if node.get('kind') == 'model' and isinstance(node.get('key'), str):
                cited.add(node['key'])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
    walk(manifest)
    cited.update(((manifest.get('body') or {}).get('models') or {}).get('catalog_keys') or [])
    return cited


def _without_uninstalled_models(manifest):
    """`manifest` sans ses citations des modèles SORTIS du corpus (`left_the_corpus_q` : désinstallés,
    ou que leur fournisseur ne liste plus) — le fichier actuel tel que la garde des pertes doit le
    lire (revérification du 2026-12-01).

    Une désinstallation retire le modèle des choix et son manifeste du corpus (`_gone_model_keys`),
    puis réexporte les apps qui le citaient (`corpus.follow_apps`). La garde des deux sens
    (`manifests/losses.py`, 2026-11-08) tenait sa citation retirée pour une PERTE et refusait
    d'écrire : `huggingface:unsloth/flux-3-image-klein-GGUF`, désinstallé par la route le 12/11 avec
    l'accord de Fabien, restait requis par le manifeste de l'imager — qui ne suivait plus rien de
    l'app depuis. Le retrait est DÉCLARÉ (la ligne porte `uninstalled_at`) : ce n'est pas une perte.
    ⚠ Une ligne ABSENTE du catalogue n'est pas concernée : une base qui a perdu des lignes est
    exactement ce que la garde existe pour voir."""
    from wama.model_manager.models import AIModel, left_the_corpus_q
    cited = _cited_model_keys(manifest)
    gone = set(AIModel.objects.filter(left_the_corpus_q(), model_key__in=cited)
               .values_list('model_key', flat=True)) if cited else set()
    if not gone:
        return manifest

    # Une CITATION, rien d'autre (revérification du 2026-12-01) : un `requires` de kind `model`, un
    # élément de `catalog_keys`, une entrée de dictionnaire DÉSIGNÉE par la clé du modèle (l'aide
    # d'un select, `help_fallback`) — jamais une chaîne égale à la clé ailleurs dans le manifeste.
    def scrub(node, key=None):
        if isinstance(node, dict):
            return {k: scrub(v, k) for k, v in node.items() if k not in gone}
        if isinstance(node, list):
            return [scrub(v) for v in node
                    if not ((key == 'catalog_keys' and isinstance(v, str) and v in gone)
                            or (isinstance(v, dict) and v.get('kind') == 'model'
                                and v.get('key') in gone))]
        return node
    return scrub(manifest)


def _nom_fichier(cle: str, connues=()) -> str:
    """Nom de fichier assaini : les clés modèle portent `:` (interdit sous Windows) et les
    snapshots HF un `/` d'organisation (`huggingface:Org/Nom`, 2026-08-27) qui créerait un
    SOUS-DOSSIER au corpus — vécu : export en échec FileNotFoundError sur le premier modèle
    installé par la chaîne générique. `~` n'appartient pas à l'alphabet des ids HF ni des
    clés WAMA : la réversibilité du glob inverse est exacte.

    `connues` : les autres clés du même lot. Deux clés qui ne diffèrent que par la CASSE
    donnent le même fichier sur un système insensible à la casse (Windows, macOS) — vécu le
    2026-09-18 : `albert:qwen3-coder-30b-A3b-instruct` a écrasé le manifeste de
    `albert:qwen3-coder-30b-a3b-instruct`, restauré par `git checkout`. On refuse, comme pour
    `__`/`~` : *refuser vaut mieux que corrompre en silence.*
    """
    if '__' in cle or '~' in cle:   # collision avec l'assainissement → le glob inverse
        raise ValueError(           # rendrait une autre clé ; refuser vaut mieux que
            f"clé {cle!r} : '__' ou '~' entre en collision "  # corrompre en silence.
            "avec l'assainissement de ':' et '/'")
    jumelles = [k for k in connues if k != cle and k.lower() == cle.lower()]
    if jumelles:
        raise ValueError(
            f"clé {cle!r} : même nom de fichier que {jumelles!r} à la casse près — sur un "
            "système insensible à la casse, l'un écraserait l'autre")
    return cle.replace(':', '__').replace('/', '~')


def _cle_du_stem(stem: str) -> str:
    return stem.replace('__', ':').replace('~', '/')


#: Clés d'`extra_info` qui décrivent L'ÉTAT DE CETTE MACHINE, pas le modèle — retirées à
#: l'export (2026-09-19). Même motif que `_missing_facets` : « le corpus ne doit contenir que du
#: DÉCLARATIF », un LLM entraîné dessus apprendrait à inventer des chemins et des états.
#:
#: Mesuré sur les 141 manifestes avant filtrage : `path` sur **82** d'entre eux, avec le chemin
#: ABSOLU de cette machine (`/mnt/d/WAMA/…`) — dans un dépôt PUBLIC, et doublon de `local_path`
#: que le write-back PRÉSERVE déjà (il ne projette jamais `extra_info`, vérifié :
#: `write_back_model` ne touche que `_CHAMPS_PROJETES` + capabilities + gated). Retirer ne perd
#: donc rien : ni au registre, ni à la composition (qui résout les requires par extraction LIVE).
#:
#: ⚠ Liste NOIRE, jamais blanche : une app qui déclare demain une méta-info propre doit la voir
#: arriver au corpus sans rien modifier ici — c'est l'ouverture que WAMA vise. On ne retire que
#: ce dont on a établi la nature.
_EXTRA_INFO_ETAT_MACHINE = frozenset({
    # Chemins de CETTE machine
    'path', 'install_dir', 'models_dir',
    # Mesures de disque — `resources.disk_gb` porte déjà le fait
    'size_bytes', 'size_mb', 'disk_gb',
    # Présence / bon fonctionnement à l'instant T
    'installed', 'ready', 'models_dir_exists', 'models_cached', 'error', 'hf_authenticated',
    # Aides d'écran du statut SAM3 (2026-09-27) : `gated` DOUBLE le champ du catalogue, les deux
    # adresses se dérivent (`platform_ref`, route du profil) — rien qui ne soit porté ailleurs
    'gated', 'access_url', 'profile_url',
    # Empreintes et marqueurs posés par la DÉCOUVERTE — dont `description_placeholder` (2026-10-30) :
    # la synchronisation le pose et le retire, il dit « rien de mieux pour l'instant », pas un fait
    # du modèle (`description_source`, lui, en est un et reste au corpus)
    'ollama_id', 'hf_snapshot', 'vram_estimated', 'update_check', 'declared',
    'description_placeholder',
    # Relevé de poids PAR COMPOSANT du snapshot LOCAL (`model_sync.persist_weights`, 19/09) :
    # il porte `root` — le chemin ABSOLU de cette machine — plus `signature` et `at`, qui ne
    # décrivent que cet exemplaire installé. Mesuré le 2026-09-20 : sans cette ligne, un export
    # a mis `/mnt/d/WAMA/…` dans **15** manifestes d'un dépôt PUBLIC, et
    # `tests_catalogues.test_aucun_chemin_absolu_de_cette_machine` l'a attrapé.
    # ⚠ Ce qui est perdu au corpus est le RELEVÉ, pas le FAIT : l'anatomie vit dans
    # `body.composition.components` (déclaratif, exporté), et le poids se re-dérive d'elle par
    # `components_for_spec`. *Une clé collante neuve n'est pas automatiquement du déclaratif :
    # la liste noire ne la connaît pas, et c'est à son auteur de l'y inscrire.*
    'weights',
    # Ce que WAMA a DÉCIDÉ de cet exemplaire (gardé par la synchro, `model_sync`) : passages de mesure
    # datés, proposition de désinstaller, « Garder » d'un administrateur — qui porte son nom de compte
    'measure_entries', 'unused', 'kept_installed',
})


def _sans_etat_machine(extra_info: dict) -> dict:
    """`extra_info` débarrassé de l'état machine — cf. `_EXTRA_INFO_ETAT_MACHINE`."""
    return {k: v for k, v in (extra_info or {}).items()
            if k not in _EXTRA_INFO_ETAT_MACHINE}


class Command(BaseCommand):
    help = "Exporte les manifestes (apps + libraries semées) en JSON — corpus d'exemples."

    def add_arguments(self, parser):
        parser.add_argument('cle', nargs='?',
                            help="Clé à exporter (app_id, ou nom de library avec --kind library). "
                                 "Défaut : toutes les apps + les libraries déjà semées.")
        parser.add_argument('--kind', default='app', choices=sorted(DOSSIERS),
                            help="Kind de la clé explicite (défaut app).")
        parser.add_argument('--out', default=None,
                            help="Dossier de sortie (défaut : celui du kind).")
        parser.add_argument('--check', action='store_true',
                            help="N'écrit rien ; code de sortie 1 si le corpus est périmé.")
        parser.add_argument('--force', action='store_true',
                            help="Écrit même les manifestes invalides (déconseillé).")
        parser.add_argument('--accept-losses', action='store_true',
                            help="Écrit aussi un manifeste qui PERDRAIT des faits du fichier "
                                 "actuel (`manifests/losses.py`) — après les avoir vérifiés.")
        parser.add_argument('--lifted', action='append', default=[], metavar='CHEMIN',
                            help="Un fait LEVÉ par le geste qui exporte (ex. "
                                 "`body.extra_info.exclusion`, une ligne rendue aux choix) : sa "
                                 "disparition n'est pas une perte. Les autres pertes restent gardées.")

    def handle(self, *args, **o):
        from django.conf import settings
        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.ingest import extract, validate
        from wama.common.manifests.ownership import is_system

        def _owned(manifest) -> str:
            return (f"élément de {manifest.get('owner')!r} : seul un élément système entre au "
                    f"corpus versionné, publié avec le dépôt")

        base = Path(settings.BASE_DIR)
        extraits = {}          # (kind, clé) → manifeste : la pré-passe requires ne ré-extrait pas

        def _extract(kind, cle):
            if (kind, cle) not in extraits:
                extraits[(kind, cle)] = extract(kind, cle)
            return extraits[(kind, cle)]

        if o['cle']:
            cibles = [(o['kind'], o['cle'])]
        elif o['kind'] == 'function':
            # Fonctions SEULES : le seul mode sans clé qui ne touche pas aux libraries
            # (venv-dépendantes) — utilisable depuis n'importe quel venv.
            cibles = [('function', k) for k in _function_keys()]
        elif o['kind'] == 'pipeline':
            cibles = [('pipeline', k) for k in _pipeline_keys()]
        elif o['kind'] == 'model':
            # Modèles SEULS, par énumération du catalogue (2026-09-19) : comme `function`, ce
            # mode ne touche pas aux libraries (venv-dépendantes), donc il est sûr partout.
            # ∪ REFRESH des déjà semés : une ligne ÉCARTÉE garde son manifeste (le YOLO visages
            # exclu le 12/08 pour 0 détection sur une scène de rue), et ce manifeste doit être
            # relu comme les autres — sinon il fossilise ce que l'export ne produit plus
            # (mesuré : il était le seul à garder un chemin absolu après le filtrage).
            semes = {_cle_du_stem(f.stem)
                     for f in (base / DOSSIERS['model']).glob('*.json')}
            cibles = [('model', k) for k in sorted(set(_model_keys()) | semes)]
        else:
            # Jumelles bac à sable EXCLUES : le corpus décrit les apps RÉELLES — une jumelle
            # est jetable et se COMPARE à sa source (route §10.3 marche S, fuite mesurée
            # 18/08 : converter_01 entrait au corpus).
            from wama.common.sandbox import non_sandbox_apps
            cibles = [('app', a) for a in non_sandbox_apps(APP_CATALOG)]
            cibles += [('library', _cle_du_stem(f.stem))
                       for f in sorted((base / DOSSIERS['library']).glob('*.json'))]
            # Modèles : DÉRIVÉS des requires des apps (composition app → model) ∪ refresh
            # des déjà exportés ∪ ÉNUMÉRATION du catalogue (2026-09-19). La dérivation seule
            # laissait dehors tout modèle qu'aucune app ne déclare — mesuré : 12 lignes cloud
            # (11 `anthropic:*` + `claude_code:default`), celles que la découverte cloud
            # apporte sans app propriétaire. Le refresh des semés reste utile : une ligne ÉCARTÉE
            # (hors `_model_keys`) garde un manifeste relu ; une ligne désinstallée ou disparue
            # voit le sien RETIRÉ (`_gone_model_keys`, 2026-10-11).
            cites = {r['key'] for genre, a in cibles if genre == 'app'
                     for r in ((_extract('app', a) or {}).get('requires') or [])
                     if isinstance(r, dict) and r.get('kind') == 'model' and r.get('key')}
            semes = {_cle_du_stem(f.stem)
                     for f in (base / DOSSIERS['model']).glob('*.json')}
            cibles += [('model', k) for k in sorted(cites | semes | set(_model_keys()))]
            # Fonctions : ÉNUMÉRÉES depuis le catalogue code (pas de semis, pas de dérivation).
            cibles += [('function', k) for k in _function_keys()]
            # Pipelines déclarés en code (D13, 2026-09-09) : même énumération, même garde.
            cibles += [('pipeline', k) for k in _pipeline_keys()]

        w, s, e, warn = self.stdout.write, self.style.SUCCESS, self.style.ERROR, self.style.WARNING
        ecrits, perimes, refuses, inchanges, removed, lossy = [], [], [], [], [], []

        # Modèles SORTIS du catalogue (désinstallés, ou sans ligne) : leur manifeste est RETIRÉ,
        # jamais ré-extrait — y compris à la clé explicite, que `uninstall_model` appelle.
        gone = _gone_model_keys(k for kind, k in cibles if kind == 'model')
        cibles[:] = [(kind, k) for kind, k in cibles if not (kind == 'model' and k in gone)]
        # Une clé sortie qui ne diffère que par la casse d'une clé qui GARDE son manifeste (vivante
        # ou écartée) désigne, sur un système insensible à la casse, le fichier de celle-ci : on ne
        # le retire jamais (le piège de `_nom_fichier`, par l'autre bout — 2026-12-02).
        kept = _kept_by_case(gone)
        for key in sorted(gone):
            path = base / (o['out'] or DOSSIERS['model']) / f"{_nom_fichier(key)}.json"
            twin = kept.get(key.lower())
            if not path.exists() or (twin and _same_file(path, path.with_name(
                    f"{_nom_fichier(twin)}.json"))):
                continue
            if o['check']:
                perimes.append(key)
                w(warn(f"  {key:14s} PÉRIMÉ (à retirer : modèle désinstallé ou hors catalogue)"))
                continue
            path.unlink()
            removed.append(key)
            w(s(f"  {key:14s} retiré — modèle désinstallé ou hors catalogue"))

        #: Les clés du lot, par kind : `_nom_fichier` y voit une collision de CASSE avant
        #: d'écrire (deux clés → un seul fichier sous Windows, vécu le 2026-09-18).
        lot = {}
        for kind, cle in cibles:
            lot.setdefault(kind, []).append(cle)
        # Une clé EXPLICITE part seule dans son lot : le contrôle de casse ne voyait donc jamais la
        # clé VIVANTE qu'elle écraserait. Récidive le 2026-10-22 par `corpus.follow` (que
        # `provenance.set_identity` appelle) : la pose d'identité sur la ligne retirée
        # `albert:qwen3-coder-30b-A3b-instruct` a réécrit le manifeste de sa jumelle en
        # minuscules. Le lot d'une clé de modèle explicite compte aussi ce que le corpus PORTE.
        if o['cle'] and o['kind'] == 'model':
            lot['model'] = sorted(set(lot.get('model', ())) | set(_model_keys()))

        for kind, app_id in cibles:
            dossier = base / (o['out'] or DOSSIERS[kind])
            if not o['check']:
                dossier.mkdir(parents=True, exist_ok=True)
            manifest = _extract(kind, app_id)
            if not manifest:
                w(e(f"  {app_id:14s} extraction impossible"))
                continue
            if not is_system(manifest):         # avant la validation : `--force` n'y peut rien
                refuses.append(app_id)
                w(e(f"  {app_id:14s} REFUSÉ — {_owned(manifest)}"))
                continue

            erreurs = list(validate(manifest) or [])
            if erreurs and not o['force']:
                refuses.append(app_id)
                w(e(f"  {app_id:14s} REFUSÉ — {len(erreurs)} erreur(s) de validation"))
                for m in erreurs[:5]:
                    w(e(f"    - {m}"))
                continue

            # Le corpus ne doit contenir que du DÉCLARATIF. `_missing_facets` (et tout futur
            # `_`) est un diagnostic DÉRIVÉ, calculé à l'extraction pour `facet_report` : un
            # LLM entraîné là-dessus apprendrait à l'inventer. Retiré du fichier, remonté en
            # console pour ne pas perdre l'information.
            body = manifest.get('body') or {}
            absentes = list(body.get('_missing_facets') or [])
            manifest = dict(manifest)
            manifest['body'] = {k: v for k, v in body.items() if not k.startswith('_')}
            # Même règle un cran plus bas : `extra_info` d'un modèle mélange le déclaratif
            # (aliases, famille, classes, contrat) et l'état de CETTE machine (chemins absolus,
            # tailles, « installé », empreintes). Seul le déclaratif est un exemple.
            if 'extra_info' in manifest['body']:
                manifest['body'] = dict(manifest['body'],
                                        extra_info=_sans_etat_machine(manifest['body']['extra_info']))

            # `sort_keys` + indentation stable : le diff git doit refléter un changement de
            # contenu, jamais un réordonnancement de dict.
            from wama.common.manifests.corpus import corpus_text
            texte = corpus_text(manifest)
            cible = dossier / f"{_nom_fichier(app_id, lot.get(kind, ()))}.json"
            actuel = cible.read_text(encoding='utf-8') if cible.exists() else None

            if actuel == texte:
                inchanges.append(app_id)
                continue
            # La garde des DEUX sens (2026-11-08) : le fichier actuel peut porter un fait que le
            # registre n'a plus — une perte en base, du code retiré, ou une édition du manifeste
            # pas encore appliquée. Le réécrire l'effacerait : il ne s'écrit que sur acceptation.
            losses = []
            if actuel is not None:
                from wama.common.manifests.losses import describe, lost_facts
                try:
                    # Un modèle désinstallé quitte le manifeste qui le citait : retrait déclaré.
                    losses = lost_facts(_without_uninstalled_models(json.loads(actuel)),
                                        json.loads(texte))
                    lifted = tuple(o.get('lifted') or ())
                    losses = [x for x in losses if not any(
                        x['path'] == p or x['path'].startswith(p + '.') for p in lifted)]
                except ValueError:
                    losses = []             # un fichier illisible n'a pas de faits à garder
            if o['check']:
                perimes.append(app_id)
                w(warn(f"  {app_id:14s} PÉRIMÉ ({'absent' if actuel is None else 'différent'})"
                       + (f" — {len(losses)} PERTE(S)" if losses else '')))
                for line in describe(losses) if losses else ():
                    w(warn(f"    - {line}"))
                continue
            if losses and not o['accept_losses']:
                lossy.append(app_id)
                w(e(f"  {app_id:14s} NON ÉCRIT — l'export PERDRAIT {len(losses)} fait(s) du "
                    f"fichier actuel :"))
                for line in describe(losses):
                    w(e(f"    - {line}"))
                continue

            cible.write_text(texte, encoding='utf-8', newline='\n')
            ecrits.append(app_id)
            note = f" · facettes absentes : {', '.join(absentes)}" if absentes else ""
            w(s(f"  {app_id:14s} écrit — {len(manifest['body'])} facettes, "
                f"{len(texte):,} octets{note}"))

        # ── Manifestes AUTORÉS : le seul angle mort de cette garde (2026-09-07) ────────────
        # Un kind sans `extract` (`dataset` : « AUTORÉ — le manifeste est l'origine ») n'a
        # rien à régénérer, donc pas d'entrée dans DOSSIERS, donc il ne passait NI par la
        # boucle ci-dessus, NI par `manifest_roundtrip` (apps seules). Résultat : le seul
        # manifeste du corpus écrit À LA MAIN était le seul qu'aucun contrôle ne relisait.
        # Rien à REGÉNÉRER ne veut pas dire rien à VALIDER — la validation, elle, ne demande
        # aucune source. Balayage par dossier NON couvert : un futur kind autoré est pris
        # automatiquement, sans qu'on ait à y penser.
        couverts = {base / d for d in DOSSIERS.values()}
        autores, invalides = [], []
        for f in sorted(base.glob('manifests/*/*.json')):
            if f.parent in couverts:
                continue
            autores.append(f)
            try:
                manuel = json.loads(f.read_text(encoding='utf-8'))
            except (ValueError, OSError) as exc:
                invalides.append((f, [f"illisible : {exc}"]))
                continue
            erreurs_a = list(validate(manuel) or [])
            if not is_system(manuel):
                erreurs_a.append(_owned(manuel))
            if erreurs_a:
                invalides.append((f, erreurs_a))
        if autores:
            rel = lambda p: p.relative_to(base).as_posix()          # noqa: E731
            for f, msgs in invalides:
                w(e(f"  {rel(f)} INVALIDE — {len(msgs)} erreur(s)"))
                for m in msgs[:5]:
                    w(e(f"    - {m}"))
            if not invalides:
                w(s(f"  {len(autores)} manifeste(s) AUTORÉ(S) relu(s) — tous valides "
                    f"({', '.join(sorted({rel(f.parent) for f in autores}))})"))

        w("")
        if o['check']:
            if perimes or refuses or invalides:
                détail = (f"{len(perimes)} à régénérer, {len(refuses)} invalide(s)"
                          + (f", {len(invalides)} autoré(s) invalide(s)" if invalides else ""))
                w(e(f"Corpus PÉRIMÉ : {détail}. "
                    f"Lancer : python manage.py manifest_export"))
                raise SystemExit(1)
            w(s(f"Corpus à jour ({len(inchanges)} manifeste(s), "
                f"+ {len(autores)} autoré(s) valide(s))."))
            return

        w(f"{len(ecrits)} écrit(s), {len(inchanges)} inchangé(s), {len(refuses)} refusé(s), "
          f"{len(removed)} retiré(s) "
          f"→ {', '.join(sorted({DOSSIERS[k] for k, _ in cibles}))}")
        if refuses:
            w(warn("Les manifestes refusés ne sont PAS des exemples utilisables : corriger "
                   "l'extraction ou la donnée source avant de les faire servir de référence."))
        if lossy:
            # Après les autres écritures, pour qu'une perte n'en bloque aucune ; une ERREUR, pour
            # que la porte du corpus (`corpus.follow`) et son appelant le sachent.
            from django.core.management.base import CommandError
            raise CommandError(
                f"{len(lossy)} manifeste(s) NON écrit(s), ils PERDRAIENT des faits du fichier "
                f"actuel ({', '.join(lossy[:5])}{'…' if len(lossy) > 5 else ''}). Vérifier chaque "
                f"perte (régression à corriger à la source, ou retrait voulu), puis relancer avec "
                f"--accept-losses.")
