"""
Registre des BACKENDS — vue DÉRIVÉE du vivier de moteurs de WAMA (demande Fabien 2026-09-03).

POURQUOI (deux besoins, une seule source)

  1. **Le LLM de la marche B** doit « piocher dans le vivier pour s'inspirer du plus
     approchant » : sans inventaire, il faut lire dix paquets `backends/` pour trouver le
     backend le plus proche de celui qu'on veut écrire. Ici, une entrée porte tout ce qui
     rend un voisinage calculable — nature d'entrée routée, SAVEUR de sortie
     (fichier/texte), paquets requis, VRAM, modèles servis.
  2. **La vision d'ensemble** depuis WAMA : une page au registre des registres, avec le
     lien modèle ↔ backend.

CE QUE CE MODULE N'EST PAS : un registre de plus. Il ne stocke RIEN et n'a pas de
rafraîchisseur (nature `DERIVED` de `registries.py`) — il LIT les déclarations qui existent
déjà, à chaque affichage :

    wama/<app>/backends/__init__.py   ROUTES / RESULT / NATURE_FIELD   (routage, marche B1)
    classes BaseModelBackend           REQUIRED_PACKAGES, recommended_vram_gb, description
    catalogue AIModel                  source=<app> + backend_ref      (modèles servis)

*Une page qui DÉRIVE ne peut pas diverger de ses sources* — c'est l'argument qui a écarté
un 5ᵉ registre pour les licences (`license_audit`), il vaut ici mot pour mot.

⚠ Le module ne cite AUCUNE app : il parcourt les apps installées et regarde si elles
portent un paquet `backends` (même règle que le registre de fonctions — « le registre ne
connaît jamais ses producteurs »). Une app ajoutée demain y apparaît sans toucher ce
fichier ; les jumelles de bac à sable sont marquées, jamais confondues avec leur source.
"""
from __future__ import annotations

import ast
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Optional

from wama.common.file_cache import FileCache

logger = logging.getLogger(__name__)

#: Saveurs de sortie déclarées par `backends/__init__.RESULT` (marche B1) — ce que le
#: backend PRODUIT, donc ce que la tâche composée en fait. Défaut historique : 'file'.
FLAVORS = {
    'file': "écrit un fichier de sortie (la tâche range le chemin)",
    'text': "rend du texte (la tâche le persiste dans la colonne déclarée)",
}


@dataclass
class BackendEntry:
    """UN backend exécutable — la maille que le LLM compare pour trouver « le plus approchant »."""
    app: str
    #: Nom du callable ou de la classe tel qu'il est routé/enregistré.
    name: str
    #: Chemin d'import relatif au paquet de l'app (`backends.image_backend.describe_image`).
    path: str
    #: Nature(s) d'entrée qui mènent ici (clés de ROUTES) — vide si le backend n'est pas routé.
    natures: List[str] = field(default_factory=list)
    flavor: str = 'file'
    #: 'route' (déclaré dans ROUTES) ou 'classe' (sous-contrat BaseModelBackend).
    kind: str = 'route'
    packages: List[str] = field(default_factory=list)
    vram_gb: Optional[float] = None
    description: str = ''
    #: Modèles du catalogue servis par ce backend (clés AIModel).
    models: List[str] = field(default_factory=list)
    #: MOTEUR déclaré par le backend lui-même (`ENGINE`) — la librairie qu'il pilote.
    engine: str = ''
    #: Ses paquets requis sont-ils présents ensemble dans un environnement d'exécution ?
    #: (`library_index.missing_modules`, `find_spec`, sans import)
    engine_installed: bool = True
    #: Modèles que le backend déclare servir (clés de son `SUPPORTED_MODELS`). C'est le lien
    #: FIN, celui qui manquait : le MOTEUR ne suffit pas comme clé de résolution — `diffusers`
    #: est piloté par 8 backends de l'imager, `transformers` par 4 backends de 4 apps
    #: différentes (mesuré le 06/09). Sans cette liste, résoudre par moteur rendrait le
    #: PREMIER backend venu — un modèle Mochi se serait vu servir par CogVideoX.
    supported_models: List[str] = field(default_factory=list)
    #: Les CLÉS DE CATALOGUE que le backend écrit lui-même dans son `SUPPORTED_MODELS`
    #: (`{'model_key': …}`, 2026-10-31) — l'autre moitié du lien, quand l'identifiant servi n'est
    #: pas le dernier segment de la clé (`pyannote/speaker-diarization-community-1` contre
    #: `speaker-diarization-community-1`). La découverte en tire le moteur d'une ligne qui n'en
    #: déclare pas (`model_registry._overlay_engines_named_by_backends`).
    served_keys: List[str] = field(default_factory=list)
    #: Module ABSOLU où la classe est définie (`wama.transcriber.backends.whisper_backend`).
    #: Le balayage le connaît depuis toujours ; il ne sortait pas. C'est LUI qui permet la
    #: résolution PARESSEUSE d'un backend par son moteur — sans lui, un appelant devrait
    #: connaître le chemin d'import, c'est-à-dire exactement ce qu'on veut supprimer.
    module: str = ''
    #: RAISON pour laquelle le backend est conservé sans qu'aucun modèle ne le désigne
    #: (`DEPRECATED`) — vide = en service. Distingue l'OUBLI (à corriger) de la DÉCISION (à
    #: laisser) : les deux se ressemblent à l'écran, ils ne se traitent pas pareil.
    deprecated: str = ''
    #: Pourquoi ce backend EN SERVICE n'a pas de ligne de catalogue : ses poids sont dans sa roue
    #: (`BUNDLED_WEIGHTS`) — vide = ses modèles sont au catalogue. L'autre décision qui explique un
    #: backend qu'aucun modèle ne désigne (2026-11-09, FER).
    bundled_weights: str = ''
    #: MOTEURS (librairies d'exécution) que ce backend appelle — DÉRIVÉS des modèles servis
    #: (`composition.runtime.engine`). ⚠ Backend ≠ moteur (recadrage Fabien 2026-09-03) : le
    #: backend est l'adaptateur WAMA (contrat load/unload/process), le moteur est la
    #: librairie qui exécute réellement le modèle (faster-whisper, coqui, audio-cpp…).
    engines: List[str] = field(default_factory=list)
    #: Moteurs déclarés mais ABSENTS de l'inventaire d'exécutables (`known_engines`).
    missing_engines: List[str] = field(default_factory=list)
    #: Comment le lien modèle↔backend a été établi : 'backend_ref' (déclaré) ou 'app' (déduit
    #: du fait que le modèle appartient à l'app). La PROVENANCE du lien se dit — un lien
    #: déduit n'a pas la valeur d'un lien déclaré.
    link: str = ''

    @property
    def signature(self) -> str:
        """Empreinte de voisinage — ce sur quoi le LLM peut trier « le plus approchant »."""
        n = '+'.join(self.natures) or '—'
        return f"{n} → {self.flavor}"


@dataclass
class AppBackends:
    app: str
    #: Jumelle de bac à sable : porte le nom de sa source (jamais comptée comme une app de plus).
    generated_from: str = ''
    routes: dict = field(default_factory=dict)
    flavor: str = 'file'
    #: Colonne de nature DÉCLARÉE (`NATURE_FIELD`) — vide si l'app s'en remet au défaut.
    nature_field: str = ''
    #: Colonne EFFECTIVEMENT lue par le corps composé : la déclarée, ou le défaut historique
    #: `media_type` (pilote converter). La page montre celle-ci — afficher un blanc là où le
    #: générateur lit `media_type` laisserait croire à un trou (relevé par un test, 03/09).
    effective_nature: str = 'media_type'
    #: La nature vient-elle d'une déclaration explicite ? (déclaré ≠ hérité du défaut)
    declared_nature: bool = False
    entries: List[BackendEntry] = field(default_factory=list)
    #: Ce qui manque pour que la chaîne de génération compose le corps de tâche de cette app.
    missing: str = ''
    #: Sous-modules du paquet qu'on n'a pas pu lire (dépendance absente) — DIT, jamais avalé.
    unreadable: List[str] = field(default_factory=list)
    #: Classes de backend RÉSOLUES (nom, cls) — sert la dérivation d'inventaire de moteurs ;
    #: la page, elle, n'affiche que les champs déclaratifs des entrées.

    #: Modèles rattachés à l'APP (lien non déclaré) et moteurs qu'ils nomment. ⚠ Ils vivent
    #: ICI et non sur chaque backend : l'attribution par app ÉTALAIT les modèles sur toutes
    #: les entrées (BarkBackend annoncé appelant coqui/higgs/kokoro — mesuré le 03/09). Une
    #: page qui étale une attribution inconnue ment plus qu'elle n'informe.
    models_app: List[str] = field(default_factory=list)
    app_engines: List[str] = field(default_factory=list)


def _init_declarations(chemin) -> dict:
    """Déclarations LITTÉRALES du `backends/__init__.py` (ROUTES/RESULT/NATURE_FIELD),
    lues sans import — même raison que `_classe_backends` : lire ne doit rien exécuter.
    Gardées sur l'empreinte du fichier (`_INITS`)."""
    try:
        return _INITS.get(chemin, _read_init_declarations)
    except OSError:
        return {}


def _read_init_declarations(chemin) -> dict:
    out = {}
    try:
        arbre = ast.parse(chemin.read_text(encoding='utf-8'))
    except (OSError, SyntaxError):
        return out
    for n in arbre.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            nom = n.targets[0].id
            if nom in ('ROUTES', 'RESULT', 'NATURE_FIELD'):
                out[nom] = _literal_value(n.value)
    return out


_CONTRAT_CACHE: Optional[tuple] = None


def _contract_abstract_methods() -> tuple:
    """Méthodes `@abstractmethod` de `BaseModelBackend`, lues par AST (source unique)."""
    global _CONTRAT_CACHE
    if _CONTRAT_CACHE is None:
        noms = set()
        try:
            base = Path(__file__).resolve().parents[1] / 'backends' / 'base.py'
            for n in ast.walk(ast.parse(base.read_text(encoding='utf-8'))):
                if isinstance(n, ast.ClassDef) and n.name == 'BaseModelBackend':
                    for s in n.body:
                        if (isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))
                                and any(getattr(d, 'id', getattr(d, 'attr', '')) == 'abstractmethod'
                                        for d in s.decorator_list)):
                            noms.add(s.name)
        except (OSError, SyntaxError) as e:
            logger.warning('[backends] contrat commun illisible : %s', e)
        _CONTRAT_CACHE = tuple(sorted(noms))
    return _CONTRAT_CACHE


def _packages_present(paquets, environments=None, presence=None) -> bool:
    """Les paquets requis s'importent-ils ensemble dans un environnement d'exécution ? —
    `library_index.missing_modules`, la question même du contrat commun (`missing_packages`),
    `find_spec` donc SANS import réel.

    ⚠ Ne PAS appeler `known_engines()` d'ici : `inventory()` alimente l'inventaire des
    moteurs, donc le consulter ici crée un CYCLE. Mesuré le 03/09 en l'écrivant :
    47 s d'empilement récursif avant qu'une exception ne l'arrête, contre 0,2 s sans.
    *Un producteur ne consulte jamais le registre qu'il alimente.*

    `environments`, `presence` : ceux de la série d'`inventory()` (`library_index.missing_modules`).
    """
    from wama.common.services.library_index import missing_modules
    return not missing_modules([nom.split('.')[0] for nom in (paquets or []) if nom],
                               environments=environments, presence=presence)


def _literal_value(noeud):
    """Valeur d'une affectation de classe si elle est LITTÉRALE, sinon None."""
    try:
        return ast.literal_eval(noeud)
    except (ValueError, SyntaxError):
        return None


def _served_keys(supported) -> list:
    """Les clés de catalogue (`model_key`) qu'un `SUPPORTED_MODELS` littéral déclare."""
    if not isinstance(supported, dict):
        return []
    return [v['model_key'] for v in supported.values()
            if isinstance(v, dict) and isinstance(v.get('model_key'), str) and v['model_key']]


#: Lecture AST PAR FICHIER, gardée sur l'empreinte du fichier (`common/file_cache.py`). La
#: résolution appelle l'inventaire en boucle (une fois par modèle) : sans ce cache, chaque appel
#: ré-analysait tous les paquets `backends/` — 6 237 `ast.parse` pour UNE extraction de
#: manifeste (mesuré le 2026-09-14). Un fichier modifié est relu : rien n'est servi périmé.
_FICHIERS_BACKENDS = FileCache()
_INITS = FileCache()


def _file_classes(f) -> tuple:
    """(classes d'UN fichier, erreur) — sa lecture AST, sans import ; valeur mise en cache."""
    classes = {}
    try:
        arbre = ast.parse(f.read_text(encoding='utf-8'))
    except (OSError, SyntaxError) as e:
        return {}, f'{f.stem} ({type(e).__name__})'
    # ⚠ Au niveau MODULE : c'est là que les backends imager posent `SUPPORTED_MODELS`
    # (vérifié sur les 8). Le lire dans le corps de classe seul le raterait entièrement.
    # On l'attribue à toute classe du fichier : un fichier de backend en déclare une, et
    # une déclaration de module vaut pour son module.
    supported, served = [], []
    for n in arbre.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1                     and getattr(n.targets[0], 'id', '') == 'SUPPORTED_MODELS':
            valeur = _literal_value(n.value)
            if isinstance(valeur, dict):
                supported = [str(k) for k in valeur]
                served = _served_keys(valeur)

    for n in arbre.body:
        if not isinstance(n, ast.ClassDef):
            continue
        bases = {b.id if isinstance(b, ast.Name) else getattr(b, 'attr', '')
                 for b in n.bases}
        attrs, propres_abstraites, definies = {}, set(), set()
        for s in n.body:
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
                attrs[s.targets[0].id] = _literal_value(s.value)
            elif isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.value is not None:
                attrs[s.target.id] = _literal_value(s.value)
            elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if any(getattr(d, 'id', getattr(d, 'attr', '')) == 'abstractmethod'
                       for d in s.decorator_list):
                    propres_abstraites.add(s.name)
                else:
                    definies.add(s.name)
            elif isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
                definies.add(s.targets[0].id)     # alias de méthode (load_model = load)
        classes[n.name] = {
            'nom': n.name, 'bases': frozenset(bases),
            'fichier': f.stem, 'attrs': attrs, 'supported': tuple(supported),
            'served': tuple(served),
            'propres_abstraites': frozenset(propres_abstraites),
            'definies': frozenset(definies)}
    return classes, ''


def _class_backends(paquet_dir, prefixe: str) -> tuple:
    """(classes, illisibles) — backends du paquet, lus par AST : AUCUN IMPORT.

    ⚠ POURQUOI STATIQUE (mesuré le 2026-09-03, après une 1ʳᵉ version qui importait) :
      • la page coûtait **9,07 s au premier affichage** par worker (import de tout le socle
        modèles — diffusers, torch…), 0,10 s ensuite : un registre qui fait payer le socle
        à son premier visiteur n'est pas un registre, c'est un chargement ;
      • surtout, IMPORTER a des EFFETS : deux backends imager ont muté `HF_HUB_CACHE` au
        niveau module (règle AGENTS.md). Le chantier HF est en cours de re-correction — une
        page de lecture ne doit dépendre d'aucun état de ce chantier. *Lire une déclaration
        ne doit jamais exécuter le code qui la porte.*

    Classification SANS import : fermeture transitive des bases (`BaseModelBackend` →
    bases métier → backends concrets). ABSTRAITE = il reste une méthode abstraite NON
    implémentée, en remontant la chaîne — ⚠ pas seulement « déclare un `@abstractmethod` » :
    mesuré le 03/09, `DetectionBackend` et `TTSBackend` sont abstraites parce qu'elles
    n'implémentent pas le contrat commun, sans rien déclarer elles-mêmes. La 1ʳᵉ règle les
    laissait passer pour des backends exécutables — un inventaire qui annonce un moteur
    inexécutable est aussi faux qu'un inventaire qui en rate un.
    """
    abstraites_du_contrat = _contract_abstract_methods()
    fichiers = sorted(paquet_dir.glob('*.py')) if paquet_dir.is_dir() else []
    classes_par_nom, unreadable = {}, []
    for f in fichiers:
        try:
            classes, erreur = _FICHIERS_BACKENDS.get(f, _file_classes)
        except OSError as e:
            classes, erreur = {}, f'{f.stem} ({type(e).__name__})'
        if erreur:
            unreadable.append(erreur)
            continue
        for nom, info in classes.items():
            classes_par_nom[nom] = dict(info, module=f'{prefixe}.{f.stem}')

    # Fermeture transitive depuis le contrat commun (les bases métier sont dans le paquet).
    backends, bougé = {'BaseModelBackend'}, True
    while bougé:
        bougé = False
        for nom, info in classes_par_nom.items():
            if nom not in backends and (info['bases'] & backends):
                backends.add(nom)
                bougé = True

    def _still_abstract(nom, vus=None):
        """Méthodes abstraites NON implémentées, en remontant la chaîne d'héritage."""
        vus = vus or set()
        if nom in vus:
            return set()
        vus.add(nom)
        info = classes_par_nom.get(nom)
        if info is None:                      # base hors paquet = le contrat commun
            return set(abstraites_du_contrat) if nom == 'BaseModelBackend' else set()
        heritees = set()
        for b in info['bases']:
            heritees |= _still_abstract(b, vus)
        return (heritees | info['propres_abstraites']) - info['definies']

    def _inherited_attrs(nom, vus=None) -> dict:
        """Attributs déclaratifs vus par la classe — les SIENS priment, le reste remonte.

        C'est ce que fait Python : une sous-classe qui ne redéclare pas `REQUIRED_PACKAGES`
        hérite celui de sa base. Le lire à plat ratait donc toute famille qui déclare une fois
        sur sa base métier (une base, N moteurs concrets en dessous). Idem pour `ENGINE`.
        """
        vus = vus or set()
        if nom in vus or nom not in classes_par_nom:
            return {}
        vus.add(nom)
        hérités = {}
        for b in classes_par_nom[nom]['bases']:
            hérités.update(_inherited_attrs(b, vus))
        hérités.update({k: v for k, v in classes_par_nom[nom]['attrs'].items() if v is not None})
        return hérités

    trouvees = [(nom, dict(info, attrs=_inherited_attrs(nom)))
                for nom, info in classes_par_nom.items()
                if nom in backends and not _still_abstract(nom)]
    return sorted(trouvees, key=lambda t: t[0]), unreadable


def _models_by_app() -> dict:
    """{app: [(clé, backend_ref, moteur)]} depuis le CATALOGUE — jamais depuis les fichiers d'app.

    Le catalogue est la source unique de lecture des méta-modèles (règle du dépôt) ; on lit
    donc `AIModel.source` (le lien app↔modèles, 91/91 mesuré le 02/08) et `backend_ref`
    quand un modèle nomme SON backend.

    Le moteur rendu est celui par lequel un BACKEND rejoint le modèle : vide pour une ligne
    qu'une brique charge elle-même (`loaded_by`, 2026-11-06), qui déclare pourtant son moteur —
    la règle de `backends.manager.backend_for_model`, dont ce relevé est la lecture sans import.
    Sans elle, Whisper tiny (`faster-whisper`) passait pour servi par le backend Whisper.
    """
    out = {}
    try:
        from wama.model_manager.models import AIModel
        # ⚠ Le champ d'identité est `model_key`, PAS `key` — écrit de mémoire à la première
        # version, l'exception était avalée et la page annonçait « 0 modèle lié » sans rien
        # dire. *Vérifier un nom de champ, ne jamais le deviner.*
        for m in AIModel.objects.all().only('model_key', 'source', 'backend_ref',
                                            'composition'):
            runtime = (m.composition or {}).get('runtime') or {}
            engine = '' if runtime.get('loaded_by') else (runtime.get('engine') or '')
            out.setdefault(m.source or '', []).append(
                (m.model_key, getattr(m, 'backend_ref', '') or '', engine))
    except Exception as e:      # hors Django/base absente : l'inventaire reste utile sans
        logger.warning('[backends] catalogue illisible : %s', e)
    return out


def inventory() -> List[AppBackends]:
    """Le vivier, DÉRIVÉ à l'appel. Une app = une entrée ; jamais de nom d'app en dur ici."""
    from django.apps import apps as django_apps

    modeles = _models_by_app()
    resultat: List[AppBackends] = []
    # Les environnements d'exécution et la présence de chaque module : lus UNE fois pour tout
    # l'inventaire, pas une fois par backend (2026-12-16 — 71 séries, 4,3 s des pages backends et
    # registres ; `library_index.missing_modules`).
    try:
        from wama.common.utils.service_supervision import executing_environments
        environments = executing_environments()
    except Exception:  # noqa: BLE001 — sans réglages : `missing_modules` lit ce processus seul
        environments = None
    presence: dict = {}

    for config in django_apps.get_app_configs():
        app = config.label
        paquet_dir = Path(config.path) / 'backends'
        if not (paquet_dir / '__init__.py').is_file():
            continue                      # pas de paquet backends : ce n'est pas un défaut
        # ROUTES/RESULT/NATURE_FIELD : lus au LITTÉRAL du `__init__.py`, sans import.
        decl = _init_declarations(paquet_dir / '__init__.py')

        marque = ''
        try:
            from wama.common.app_registry import APP_CATALOG
            marque = (APP_CATALOG.get(app) or {}).get('generated_from') or ''
        except Exception:
            pass

        routes = dict(decl.get('ROUTES') or {})
        result = decl.get('RESULT') or {}
        flavor = (result.get('kind') if isinstance(result, dict) else '') or 'file'
        nature_field = decl.get('NATURE_FIELD') or ''

        # Modèles servis. ⚠ FAIT MESURÉ le 2026-09-03 : `AIModel.backend_ref` porte
        # aujourd'hui un nom d'APP (`sam3` → 'anonymizer'), pas un nom de backend — son sens
        # actuel est « cette app assume le moteur » (cf. `backends/manager.backend_missing`).
        # On ne fabrique donc PAS un lien fin qui n'existe pas : un `backend_ref` qui nomme
        # une entrée du vivier vaut lien DÉCLARÉ ; sinon le modèle est rattaché à l'app et la
        # page le dit « déduit ». C'est exactement le chantier ouvert (rendre `backend_ref`
        # déclaratif au manifeste modèle) — le laisser visible vaut mieux que le maquiller.
        par_ref, niveau_app = {}, []
        noms_connus = set()
        for chemin in routes.values():
            noms_connus.add(chemin.rsplit('.', 1)[-1])
        engine_of = {}
        for cle, ref, engine in modeles.get(app, []):
            if engine:
                engine_of[cle] = engine
            if ref and ref != app:
                par_ref.setdefault(ref, []).append(cle)
            else:
                niveau_app.append(cle)

        entries: List[BackendEntry] = []

        #: ① Les callables ROUTÉS — la maille de la marche B1.
        chemins = {}
        for nature, chemin in routes.items():
            chemins.setdefault(chemin, []).append(nature)
        for chemin, natures in chemins.items():
            nom = chemin.rsplit('.', 1)[-1]
            servis_r = sorted(par_ref.get(nom, []))
            mot_r = sorted({engine_of[c] for c in servis_r if c in engine_of})
            entries.append(BackendEntry(
                app=app, name=nom, path=chemin, natures=sorted(natures), flavor=flavor,
                kind='route', models=servis_r, engines=mot_r,
                missing_engines=[],
                link='backend_ref' if servis_r else ''))

        #: ② Les CLASSES au contrat commun (modèles chargés, VRAM comptée).
        classes, unreadable = _class_backends(paquet_dir, f'{config.name}.backends')
        for nom, info in classes:
            servis = sorted(par_ref.get(nom, []))
            entries.append(BackendEntry(
                app=app, name=nom,
                path=f"backends.{info['fichier']}.{nom}",
                module=info.get('module', ''),
                # ⚠ DEUX emplacements, mesurés : les backends vidéo de l'imager posent
                # `SUPPORTED_MODELS` au niveau MODULE, le `DiffusersBackend` générique
                # dans le CORPS DE CLASSE. Ne lire que l'un des deux ratait 4 modèles —
                # j'avais généralisé après avoir ouvert deux fichiers.
                supported_models=sorted(set(info.get('supported') or [])
                                        | set(info['attrs'].get('SUPPORTED_MODELS') or [])),
                served_keys=sorted(set(info.get('served') or [])
                                   | set(_served_keys(info['attrs'].get('SUPPORTED_MODELS')))),
                natures=[], flavor=flavor, kind='classe',
                packages=list(info['attrs'].get('REQUIRED_PACKAGES') or []),
                vram_gb=info['attrs'].get('recommended_vram_gb'),
                description=(info['attrs'].get('description') or '').strip(),
                engine=(info['attrs'].get('ENGINE') or '').strip(),
                deprecated=(info['attrs'].get('DEPRECATED') or '').strip(),
                bundled_weights=(info['attrs'].get('BUNDLED_WEIGHTS') or '').strip(),
                engine_installed=_packages_present(info['attrs'].get('REQUIRED_PACKAGES'),
                                                   environments, presence),
                models=servis,
                engines=sorted({engine_of[c] for c in servis if c in engine_of}),
                missing_engines=[],
                link='backend_ref' if servis else ''))

        if not entries and not unreadable and not routes:
            # ⚠ Une app à paquet `backends/` mais SANS backend exécutable reste inventoriée
            # (anonymizer, mesuré le 03/09 : sa seule classe est une base métier abstraite).
            # La faire disparaître dirait « pas de paquet » là où il faut dire « aucun
            # backend exécutable » — un vide non expliqué se lit comme un oubli.
            resultat.append(AppBackends(app=app, generated_from=marque, routes={},
                                        missing="aucun backend EXÉCUTABLE (bases métier "
                                               "abstraites seules) — et pas de ROUTES : le "
                                               "corps de tâche généré reste un trou marqué"))
            continue

        # Ce qui manque pour COMPOSER (dit ici parce que c'est la seule page qui voit les
        # trois déclarations ensemble ; la grille le mesure app par app, cf. backend_routes).
        missing = ''
        if not routes:
            missing = "pas de ROUTES — le corps de tâche généré reste un trou marqué"
        elif flavor == 'text' and not (result.get('field') if isinstance(result, dict) else ''):
            missing = "RESULT.kind='text' sans `field` — la tâche ne saurait où persister"
        elif not nature_field and 'media_type' not in routes:
            missing = ''      # défaut historique media_type : légitime, rien à signaler

        resultat.append(AppBackends(
            app=app, generated_from=marque, routes=routes, flavor=flavor,
            nature_field=nature_field,
            effective_nature=nature_field or 'media_type',
            declared_nature=bool(nature_field),
            entries=entries, missing=missing, unreadable=unreadable,
            models_app=sorted(niveau_app),
            app_engines=sorted({engine_of[c] for c in niveau_app if c in engine_of})))

    return sorted(resultat, key=lambda a: (bool(a.generated_from), a.app))


def summary() -> dict:
    """Chiffres de tête de page + le vivier. Aucun compteur recopié ailleurs (un chiffre vit
    à UN endroit) : tout est dérivé de `inventory()`."""
    apps = inventory()
    reels = [a for a in apps if not a.generated_from]
    entrees = [e for a in reels for e in a.entries]
    # ⚠ Un modèle servi par plusieurs entrées d'une même app (rattachement de NIVEAU APP)
    # ne compte qu'UNE fois : un total qui additionne les cartes annoncerait plus de modèles
    # liés que le catalogue n'en a — *un chiffre qui gonfle tout seul ne mesure plus rien*.
    lies = ({(e.app, m) for e in entrees for m in e.models}
            | {(a.app, m) for a in reels for m in a.models_app})
    declares = {(e.app, m) for e in entrees if e.link == 'backend_ref' for m in e.models}
    return {
        'apps': apps,
        'apps_count': len(reels),
        'backends_count': len(entrees),
        'routes_count': sum(len(a.routes) for a in reels),
        'saveurs': {s: sum(1 for e in entrees if e.flavor == s) for s in FLAVORS},
        'without_routes': sorted(a.app for a in reels if not a.routes),
        'linked_models': len(lies),
        #: Part du lien FIN (backend_ref nommant un backend) — 0 aujourd'hui : `backend_ref`
        #: porte un nom d'app. Le chiffre EST le chantier, la page ne le cache pas.
        'declared_link_models': len(declares),
        #: MOTEURS distincts appelés par les backends (≠ nombre de backends : plusieurs
        #: backends peuvent appeler le même moteur, et un backend peut n'en déclarer aucun).
        'engines': sorted({m for e in entrees for m in e.engines}
                          | {m for a in reels for m in a.app_engines}),
        'missing_engines': sorted({m for e in entrees for m in e.missing_engines}),
        'runnable_engines': sorted({e.engine for a in reels for e in a.entries
                                       if e.engine and e.engine_installed}),
    }


class _DeclaredEngine:
    """Ce qu'un inventaire de moteurs doit exposer, sans importer le backend.

    `register_engine_inventory` accepte un mapping {moteur: porteur} et `known_engines()`
    ne retient que les porteurs dont `missing_packages()` est vide. On rend donc un objet
    minimal qui répond à ce contrat en STATIQUE (`find_spec` sur les paquets déclarés) :
    importer la classe coûterait le socle modèles entier et rouvrirait la porte aux effets
    de bord d'import que ce chantier vient de fermer.
    """

    __slots__ = ('engine', 'packages')

    def __init__(self, engine: str, packages):
        self.engine, self.packages = engine, list(packages or [])

    # ⚠ Ce porteur ne RÉSOUT PAS la classe, et c'est délibéré depuis le 2026-09-07. Une
    # méthode `resolve()` a vécu ici quelques heures : je l'avais écrite AVANT `resolve_backend`
    # ci-dessous, qui fait mieux — elle voit TOUS les candidats d'un moteur, là où le porteur
    # ne connaît que le premier retenu par `setdefault`. Elle n'a jamais eu d'appelant, et
    # deux chemins pour la même question, c'est celui qu'on n'utilise pas qui diverge.
    # *Un chemin parallèle ne se signale pas : il attend.*

    def missing_packages(self):
        """La règle même du contrat commun (`library_index.missing_modules`) : [] dès qu'un
        environnement d'exécution porte tous ses paquets."""
        from wama.common.services.library_index import missing_modules
        return missing_modules(self.packages)

    def __repr__(self):
        return f'<moteur {self.engine}>'


_ENGINES_CACHE: Optional[dict] = None
#: Le TÉMOIN partagé des moteurs déclarés (cache Django, donc Redis en service) : un processus qui
#: écrit un backend à chaud le déplace (`forget_declared_engines`), les autres le relisent au plus
#: une fois par `ENGINES_RECHECK_S` — la durée des trois caches voisins (`manager.ENGINE_CACHE_TTL_S`).
ENGINES_STAMP_KEY = 'wama:engines:stamp'
ENGINES_RECHECK_S = 60.0
_ENGINES_STAMP = None
_ENGINES_CHECKED = 0.0


def _shared_engines_stamp():
    try:
        from django.core.cache import cache
        return cache.get(ENGINES_STAMP_KEY)
    except Exception:               # hors Django, ou cache injoignable : pas de témoin
        return None


def forget_declared_engines() -> None:
    """Les moteurs déclarés ont CHANGÉ sans redémarrage — « Valider » vient d'écrire un backend
    (`backend_proposals.apply`), une librairie ou un moteur vendorisé vient d'arriver : ce processus
    relit au prochain appel, et le témoin partagé le fait relire aux autres dans la minute.

    2026-12-02 : `_ENGINES_CACHE` vivait autant que le processus, sur l'hypothèse « le code ne
    change pas sans redémarrage » — que la validation d'un backend contredit. Un moteur NEUF
    restait « sans backend installé » jusqu'à la relance, et la route d'intégration disait une
    étape fausse juste après « Valider » (vécu : `inworld-voice-isolation`). La porte prévue
    (`manager.invalidate_engine_cache`) vidait trois caches, pas celui-ci."""
    global _ENGINES_CACHE
    _ENGINES_CACHE = None
    try:
        import time

        from django.core.cache import cache
        cache.set(ENGINES_STAMP_KEY, time.time(), None)
    except Exception:
        logger.debug("[engines] témoin partagé non écrit", exc_info=True)


def declared_engines() -> dict:
    """{moteur: classe de backend} DÉRIVÉ des déclarations `ENGINE` des backends.

    C'est l'autre moitié du lien modèle↔moteur (2026-09-03) : le modèle déclare le moteur
    qu'il EXIGE (`composition.runtime.engine`), le backend déclare celui qu'il SAIT piloter,
    et l'inventaire des exécutables se DÉRIVE — plus de liste tenue à la main (avant ce
    jour : 2 apps sur 9 en enregistraient une, donc `known_engines()` était structurellement
    incomplet et un modèle pouvait être grisé faute d'inventaire, pas faute de moteur).

    Rendu au format MAPPING attendu par `register_engine_inventory` (il seul permet de
    remonter au contrat du backend : PIP_PACKAGES, missing_packages).

    Le cache se vide par `forget_declared_engines` (la porte : `manager.invalidate_engine_cache`),
    ici tout de suite et dans les autres processus en une minute.

    ⚠ Appelé PARESSEUSEMENT (jamais au démarrage) et mis en cache : le balayage importe les
    sous-modules de backends. Mesuré le 03/09 : 0,13 s et — depuis le correctif HF cache de
    l'instance parallèle — AUCUNE mutation de `HF_HUB_CACHE` (c'était le risque : deux
    backends imager mutaient l'environnement au niveau module).
    """
    import time
    global _ENGINES_CACHE, _ENGINES_STAMP, _ENGINES_CHECKED
    now = time.monotonic()
    if _ENGINES_CACHE is not None and now - _ENGINES_CHECKED >= ENGINES_RECHECK_S:
        # Un AUTRE processus a-t-il écrit un backend ? Une lecture du témoin par minute au plus.
        _ENGINES_CHECKED = now
        stamp = _shared_engines_stamp()
        if stamp != _ENGINES_STAMP:
            _ENGINES_STAMP, _ENGINES_CACHE = stamp, None
    if _ENGINES_CACHE is None:
        _ENGINES_STAMP, _ENGINES_CHECKED = _shared_engines_stamp(), now
        carte = {}
        for a in inventory():
            if a.generated_from:
                continue                    # une jumelle n'ajoute aucun moteur au parc
            for e in a.entries:
                if e.engine:
                    carte.setdefault(e.engine,
                                     _DeclaredEngine(e.engine, e.packages))
        _ENGINES_CACHE = carte
    return dict(_ENGINES_CACHE)


def count() -> int:
    """Total de backends du vivier (apps réelles) — pour le registre des registres. Le même ensemble
    que `summary()['backends_count']` (les entrées des apps hors jumelles), lu sur le vivier mémorisé
    de la résolution (2026-12-16 : la page des registres refaisait un inventaire complet, 4,4 s, pour
    un seul nombre)."""
    return len(resolvable_entries())


def orphelins(entrees, servis) -> tuple:
    """(muets, expliqués) — backends qu'AUCUN modèle ne désigne, séparés par la RAISON.

    PURE et sans I/O, donc utilisable des deux côtés du partage consigné le 2026-09-06 : la
    COMMANDE (`check_backend_links`) l'appelle sur le catalogue RÉEL, le TEST sur des cas SEMÉS.
    Écrite le 2026-09-08 après avoir REFAIT le défaut qu'elle évite : un invariant qui parcourt
    le catalogue depuis un `TestCase` mesure la base de TEST — vide — et déclare TOUT orphelin.

    `servis` : noms de classes que le catalogue désigne (via le lien déclaré).
    Un backend MUET est un OUBLI (le lien modèle→moteur manque) ; un backend EXPLIQUÉ est une
    DÉCISION (`DEPRECATED` dit pourquoi on le garde, `BUNDLED_WEIGHTS` pourquoi il sert sans ligne).
    Les deux se ressemblent à l'écran, ils ne se traitent pas pareil — c'est toute la raison de
    cette séparation.
    """
    vus = set(servis)
    classes = [e for e in entrees if e.kind == 'classe' and e.name not in vus]
    return ([e for e in classes if not (e.deprecated or e.bundled_weights)],
            [e for e in classes if e.deprecated or e.bundled_weights])


#: Le vivier de la résolution, mémorisé `ENGINE_CACHE_TTL_S` comme le verdict d'importabilité
#: (`backends/manager.py`) et vidé par la même porte, `invalidate_engine_cache()` (installeurs,
#: backend proposé validé). Le mémo vivait en COPIE dans `_unserved_by_task_contract` (2026-09-30)
#: et nulle part ailleurs : toute autre résolution sans `entries=` relisait l'inventaire —
#: mesuré le 2026-10-13, **6,2 s** de la page du Transcriber (`backend_for_key` par card, 0,77 s
#: chacun : 1 000 `stat` sur `/mnt/d`, `find_spec` de chaque paquet requis).
_RESOLVABLE_CACHE: dict = {}


def resolvable_entries() -> List[BackendEntry]:
    """Le vivier que la résolution consulte — jumelles de bac à sable exclues. Un appelant qui
    résout EN SÉRIE peut toujours le lire une fois et le passer en `entries=` ; sans lui, la
    lecture est mémorisée une minute (cf. `_RESOLVABLE_CACHE`)."""
    import time
    from wama.common.backends.manager import ENGINE_CACHE_TTL_S
    now = time.monotonic()
    hit = _RESOLVABLE_CACHE.get('entries')
    if hit is None or now - hit[0] >= ENGINE_CACHE_TTL_S:
        hit = _RESOLVABLE_CACHE['entries'] = (
            now, [e for a in inventory() if not a.generated_from for e in a.entries])
    return list(hit[1])


#: CONTRAT d'une tâche : `tâche → (module du paquet backends, classe, LIANT ?)`. Sert deux fois :
#: la base qu'un backend ÉCRIT pour cette tâche doit implémenter (rôle `backend`, marche B2), et,
#: quand il est LIANT, un filtre de la résolution (2026-09-29, décision de Fabien).
#: POURQUOI LE FILTRE. Un moteur de niveau BIBLIOTHÈQUE (`onnxruntime`) est partagé entre tâches :
#: le 1ᵉʳ modèle texte→image ONNX (Supra2-IMG) déclaré avant son backend était routé vers
#: `AIUpscaler`, seul backend `onnxruntime` et sans liste de modèles — la règle « un seul backend
#: déclare ce moteur → c'est lui » ne regardait pas CE QUE le backend sait faire.
#: POURQUOI « LIANT » ET PAS TOUS. Mesuré sur le catalogue avant d'écrire la règle : 49 routages
#: conformes, et 3 modèles `detect` servis — légitimement — par des backends qui dérivent
#: directement du contrat commun (LocateAnything, Table Transformer). `detect` choisit la base
#: d'un NOUVEAU backend ; il n'a pas le droit d'en refuser un existant.
TASK_CONTRACTS = {
    'text-to-image': ('image_generation_base', 'ImageGenerationBackend', True),
    'text-to-video': ('image_generation_base', 'ImageGenerationBackend', True),
    'image-to-video': ('image_generation_base', 'ImageGenerationBackend', True),
    'text-to-speech': ('tts_base', 'TTSBackend', True),
    # 2026-10-01 : la signature que le composer appelle, enfin DÉCLARÉE (cf. music_generation_base).
    # LIANT depuis le 2026-10-05 : les trois backends musicaux en dérivent (AudioCraft, audio.cpp,
    # YuE2 — mesuré : routage inchangé pour les cinq modèles servis). Non liant, il laissait
    # ACE-Step (moteur `transformers`, aucun backend musical) réputé exécutable : proposé au select
    # sans grisage, TIRABLE par « auto », puis en échec au lancement. Liant, il est dit inlançable.
    'text-to-music': ('music_generation_base', 'MusicGenerationBackend', True),
    # 2026-10-03 : l'audio → sa partition (SheetSage2), maillon du cover. Écrit AVANT le backend,
    # pour que le rôle `backend` le reçoive. Non liant, comme `text-to-music`.
    'audio-to-score': ('score_extraction_base', 'ScoreExtractionBackend', False),
    # 2026-10-16 : l'audio → un MIDI par instrument (MuScriptor), la « Partition complète » du
    # composer. Écrit avant le backend, non liant comme `audio-to-score`.
    'audio-to-midi': ('midi_extraction_base', 'MidiExtractionBackend', False),
    # 2026-11-06 : une page de partition imprimée → son MusicXML (copisteria), la lecture de
    # partition du Reader. Écrit avant le backend, non liant comme les deux autres tâches de partition.
    'image-to-score': ('score_reading_base', 'ScoreReadingBackend', False),
    # 2026-11-12 : un audio → une piste par source (Demucs v4), les pistes séparées du composer.
    # LIANT : `torch` n'est pas un moteur, mais `demucs` pourrait servir une autre tâche un jour —
    # c'est ce contrat qui borne le séparateur à la sienne.
    'audio-source-separation': ('source_separation_base', 'SourceSeparationBackend', True),
    # 2026-12-26 : des réglages → un personnage 3D (MPFB), l'app de modélisation (`ROADMAP §17ter`). LIANT :
    # un modèle de cette tâche n'est servi que par un moteur qui tient ses deux règles — adulte, habillé.
    'character-creation': ('character_creation_base', 'CharacterCreationBackend', True),
    # 2026-12-27 : une ou plusieurs photos d'un objet → son maillage (`ROADMAP §17ter.1`, marche ②), écrit avant
    # le deuxième moteur. LIANT : le seul modèle de la tâche au catalogue, TripoSR, est servi par une classe du contrat.
    'image-to-3d': ('image_to_3d_base', 'ImageTo3DBackend', True),
    # 2026-12-30 : un objet 3D immobile → le même avec un squelette (marche ④). LIANT, comme les autres tâches 3D : un
    # moteur hors contrat pourrait refaire l'objet au lieu de l'articuler.
    'rigging': ('rigging_base', 'RiggingBackend', True),
    # 2026-12-30 : des photos d'un lieu → ce lieu en mètres (marche ⑥). LIANT : un moteur d'`image-to-3d` y inventerait ce
    # qu'aucune photo ne montre.
    'place-reconstruction': ('place_reconstruction_base', 'PlaceReconstructionBackend', True),
    # RESTAURATION AUDIO (2026-12-02) : le contrat des deux moteurs de l'enhancer (Resemble,
    # DeepFilterNet) et de tout modèle `audio-enhance` qui arrive par la route (Voice Isolator).
    # LIANT depuis le 2026-12-03, après mesure du catalogue (la règle de l'en-tête de cette table) :
    # les trois modèles installés de la tâche sont servis par une classe du contrat
    # (`enhancer:deepfilternet`, `enhancer:resemble`, `huggingface:inworld/voice-isolator` une fois
    # son backend remplacé par la route) — routage inchangé pour les trois. Non liant, un backend
    # hors contrat restait réputé servir un modèle de la tâche.
    'audio-enhance': ('audio_enhancement_base', 'AudioEnhancementBackend', True),
    'transcription': ('speech_to_text_base', 'SpeechToTextBackend', True),
    # 2026-11-06 : la langue PARLÉE d'un audio (Whisper tiny, la sonde du transcriber), chargée
    # jusque-là hors du contrat par `spoken_language`. LIANT : `faster-whisper` est le moteur de
    # deux backends, et c'est ce contrat qui sépare l'identificateur du transcripteur.
    'language-identification': ('language_identification_base', 'LanguageIdentificationBackend',
                                True),
    # 2026-11-08 : la fin d'un tour de parole (Smart Turn, l'écoute de l'assistant), chargée
    # jusque-là hors du contrat par le service vocal. LIANT : `onnxruntime` est le moteur de
    # plusieurs backends, et c'est ce contrat qui borne le juge à sa tâche.
    'end-of-turn': ('end_of_turn_base', 'EndOfTurnBackend', True),
    # 2026-11-09 : ce qu'on lit sur un visage (émotions, âge, genre : DeepFace, FER), appelé jusque-là
    # depuis `emotions.EmotionRecognizer`, à côté du contrat. LIANT : c'est la première tâche du
    # service TensorFlow, et ce contrat qui borne ses backends.
    'face-analysis': ('face_analysis_base', 'FaceAnalysisBackend', True),
    # 2026-10-07 : la signature que les trois moteurs OCR partageaient sans la déclarer. LIANT :
    # un modèle d'OCR n'est servi que par un backend OCR — c'est ce qui borne `GlmOcrBackend`
    # (moteur `ollama`, qui sert aussi le chat) à sa tâche.
    'ocr': ('ocr_base', 'OCRBackend', True),
    # 2026-11-07 : l'angle dont une page est tournée (le classifieur de docTR), chargé jusque-là
    # hors du contrat par `ocr_base`. LIANT : `doctr` est le moteur de deux backends, et c'est ce
    # contrat qui sépare le classifieur du lecteur.
    'page-orientation': ('page_orientation_base', 'PageOrientationBackend', True),
    # 2026-11-07 : un instrument de mesure appris (LPIPS, le banc d'agrandissement), chargé jusque-là
    # hors du contrat par le banc. LIANT, comme les deux précédents.
    'quality-metric': ('quality_metric_base', 'QualityMetricBackend', True),
    # 2026-11-08 : les repères d'un visage (le Face Landmarker du Face Analyzer), chargés jusque-là
    # hors du contrat par l'app. LIANT : `mediapipe` sert aussi les gestes de la main (au
    # navigateur), et c'est ce contrat qui borne le backend à sa tâche.
    'face-landmark-detection': ('face_landmark_detection_base', 'FaceLandmarkDetectionBackend', True),
    'detect': ('detection_base', 'DetectionBackend', False),
    # 2026-10-28 : les données personnelles d'un texte (ROADMAP §16.4bis). Écrit AVANT les
    # backends, comme `audio-to-score`. LIANT, comme l'OCR : un modèle `pii-detection` n'est servi
    # que par un détecteur du contrat — c'est par lui qu'il entre dans l'union de `common/privacy`.
    'pii-detection': ('pii_detection_base', 'PIIDetectionBackend', True),
}


#: Lignées déjà lues, par (module, classe) — 2026-09-30. Une lignée ne change qu'avec le CODE, et
#: un module existant ne change pas sans redémarrage du processus (un backend écrit à chaud par
#: « Valider » est un module NEUF, donc une clé neuve : rien à oublier ici — les moteurs
#: déclarés, eux, s'oublient par `forget_declared_engines`). Mesuré :
#: relire le paquet coûtait ~0,08 s par candidat sur `/mnt/d`, soit 10 à 15 s pour une seule liste
#: d'options quand le verdict par contrat résout chaque modèle.
_LINEAGE_CACHE: dict = {}


def contract_engines(task: str) -> dict:
    """Moteur → `(module, classe)` des backends CONCRETS du contrat de `task`, lus par AST dans
    le paquet commun des backends — SANS Django et SANS import.

    Pour un DISPATCH PAR MOTEUR hors Django (2026-10-12) : le service TTS ne lit pas le catalogue
    (son appelant Django lui passe le moteur déclaré, `engine_for_model`) ; il lui faut seulement
    la classe qui pilote ce moteur. Le synthesizer l'écrivait dans une table (`ENGINE_BACKENDS`)
    qui redisait le `ENGINE` de chaque backend (`ROUTE §1554`) : elle se DÉRIVE ici de cette
    déclaration et du contrat de la tâche. Un moteur que deux backends du contrat déclarent est
    ÉCARTÉ, jamais départagé au hasard (règle 3 de `resolve_entry`) — et dit au journal."""
    contract = TASK_CONTRACTS.get(task)
    if not contract:
        return {}
    from types import SimpleNamespace
    package = Path(__file__).resolve().parents[1] / 'backends'
    found, _unreadable = _class_backends(package, 'wama.common.backends')
    out, ambiguous = {}, set()
    for name, info in found:
        engine = (info.get('attrs') or {}).get('ENGINE')
        # La lignée par la lecture commune (`_class_lineage`, mémorisée) — celle du filtre LIANT.
        lineage = _class_lineage(SimpleNamespace(module=info['module'], name=name)) or set()
        if not engine or (contract[1] not in lineage and name != contract[1]):
            continue
        if engine in out:
            ambiguous.add(engine)
        out[engine] = (info['module'], name)
    for engine in ambiguous:
        logger.warning('[backends] contrat %s : moteur %r déclaré par plusieurs backends — écarté',
                       task, engine)
        out.pop(engine, None)
    return out


def _class_lineage(entry) -> Optional[set]:
    """Ancêtres (noms) de la classe d'une entrée, lus par AST dans le paquet de son module —
    None si la classe n'y est pas trouvée (on ne conclut pas d'une absence)."""
    if not entry.module or not entry.name:
        return None
    key = (entry.module, entry.name)
    if key not in _LINEAGE_CACHE:
        _LINEAGE_CACHE[key] = _read_class_lineage(entry)
    return _LINEAGE_CACHE[key]


#: Les bases de chaque classe d'un paquet, par paquet — 2026-12-15. `_read_class_lineage` relisait
#: le paquet ENTIER pour chaque classe : un `stat` par fichier (~120) à chaque lecture, 71 lectures
#: au premier chargement des outils de l'assistant (`contract_engines`), soit 8 634 `stat` sur
#: `/mnt/d` et 33 s de la première page servie après une relance (mesuré ce jour). La table se garde
#: tant que la LISTE des fichiers du paquet ne change pas, et une classe qu'elle ne connaît pas fait
#: relire le paquet (un backend écrit à chaud dans un fichier existant) : la fraîcheur d'avant —
#: celle de `_LINEAGE_CACHE`, qui ne relit jamais une classe déjà lue —, sans ses `stat`.
_PACKAGE_BASES: dict = {}


def _package_bases(package: Path, name: str) -> dict:
    """{classe: noms de ses bases directes} pour toutes les classes du paquet `package`."""
    files = tuple(sorted(package.glob('*.py')))
    hit = _PACKAGE_BASES.get(package)
    if hit is not None and hit[0] == files and name in hit[1]:
        return hit[1]
    bases = {}
    for f in files:
        classes, _ = _FICHIERS_BACKENDS.get(f, _file_classes)
        for nom, info in classes.items():
            bases.setdefault(nom, set()).update(info['bases'])
    _PACKAGE_BASES[package] = (files, bases)
    return bases


def _read_class_lineage(entry) -> Optional[set]:
    """La lecture elle-même (cf. `_class_lineage`, qui la mémorise)."""
    import wama
    package = Path(wama.__file__).resolve().parent.parent.joinpath(*entry.module.split('.')[:-1])
    bases = _package_bases(package, entry.name)
    if entry.name not in bases:
        return None
    seen, todo = set(), [entry.name]
    while todo:
        for b in bases.get(todo.pop(), ()):
            if b not in seen:
                seen.add(b)
                todo.append(b)
    return seen


def _liant_contracts(entry) -> set:
    """Tâches dont le contrat LIANT est dans la lignée de l'entrée (vide si lignée illisible)."""
    lineage = _class_lineage(entry)
    if lineage is None:
        return set()
    return {task for task, (_mod, cls, liant) in TASK_CONTRACTS.items()
            if liant and (cls in lineage or entry.name == cls)}


def _is_remote_engine(engine: str) -> bool:
    """Le moteur est-il une source qui sert PLUSIEURS tâches hors du processus WAMA ? La
    DÉCLARATION du registre des sources (`external_sources.serves_many_tasks`) : un fournisseur
    LLM (Albert), et Ollama depuis le 2026-10-07 — qui héberge l'OCR (`glm-ocr`) à côté du chat.
    Jamais un nom de moteur écrit ici."""
    from wama.common import external_sources
    return external_sources.serves_many_tasks(engine)


def resolve_entry(engine: str, model_id: str = '', entries=None,
                  task: str = '') -> Optional[BackendEntry]:
    """ENTRÉE du vivier qui sait exécuter `model_id` avec `engine` — ou None. STATIQUE :
    rien n'est importé, c'est la moitié « décision » de `resolve_backend`, séparée le
    2026-09-08 pour que la grille de conformité puisse lire les FICHIERS d'un backend résolu
    sans exécuter le code qui les porte (règle de `_class_backends`).

    ⚠ LE MOTEUR NE SUFFIT PAS COMME CLÉ, et c'est le défaut qu'une première version de cette
    résolution avait : `diffusers` est piloté par 8 backends de l'imager, `transformers` par 4
    backends de 4 apps. Prendre « le premier qui déclare ce moteur » servait un modèle Mochi
    par CogVideoX — silencieusement.

    Ordre de décision, du plus DÉCLARÉ au plus déduit :
      1. un seul backend déclare ce moteur → c'est lui, sans ambiguïté — sauf, sous un contrat
         de tâche LIANT, s'il déclare une liste de modèles qui ne contient pas celui-ci ;
      2. plusieurs, et l'un déclare `model_id` dans son `SUPPORTED_MODELS` → c'est lui ;
      3. plusieurs, aucun ne le déclare → **None**. On ne devine pas : rendre un backend au
         hasard est pire que ne rien rendre, parce que l'erreur serait silencieuse.

    `entries` : le vivier déjà lu, pour un appelant qui résout en série (une lecture AST
    par appel coûterait N balayages du paquet pour N modèles).

    `task` (2026-09-29) : la tâche du modèle. Quand son contrat est LIANT (`TASK_CONTRACTS`), un
    backend qui n'en dérive pas est écarté AVANT les trois règles — un upscaler n'exécute pas
    un modèle texte→image, même s'il est le seul à piloter `onnxruntime`.
    """
    if not engine:
        return None
    candidats = engine_candidates(engine, entries, task=task)
    contract = TASK_CONTRACTS.get(task or '')
    if not candidats:
        return None
    if len(candidats) == 1:
        only = candidats[0]
        # Sous un contrat LIANT, le candidat unique qui DÉCLARE sa liste de modèles ne sert que
        # ceux-là (2026-09-30). `QwenASRBackend` est le seul backend de transcription du moteur
        # `transformers` : la règle 1 lui confiait FrWhisper et LinTO, deux modèles installés
        # « poids seulement » qu'il ne sait pas charger — en silence, jusqu'au lancement. Mesuré
        # sur tout le catalogue : ces deux routages-là changent, et aucun autre. Hors contrat
        # liant (moteur de bibliothèque partagé, `pyannote`), la liste reste indicative.
        if (model_id and contract and contract[2] and only.supported_models
                and model_id not in only.supported_models):
            logger.debug("[engines] %s / %s : %s ne sert que %s", engine, model_id, only.name,
                         only.supported_models)
            return None
        return only
    exacts = [e for e in candidats if model_id and model_id in e.supported_models]
    if len(exacts) == 1:
        return exacts[0]
    if len(exacts) > 1:
        # Un générique et un spécialisé qui déclarent le même modèle (vécu sur l'imager jusqu'au
        # 2026-12-03 : `DiffusersBackend` listait les modèles de FLUX.2 Klein et de Qwen-Image,
        # qu'il n'exécutait pas). Règle : LE PLUS SPÉCIFIQUE gagne (celui qui déclare le moins de
        # modèles). Heuristique ASSUMÉE, et bornée : à égalité on rend None
        # plutôt que de tirer au sort — une erreur silencieuse coûte plus qu'un refus.
        exacts.sort(key=lambda e: len(e.supported_models))
        if len(exacts[0].supported_models) < len(exacts[1].supported_models):
            return exacts[0]
    logger.debug("[engines] %s : %d backends, %s indécidable", engine, len(candidats), model_id)
    return None


def engine_candidates(engine: str, entries=None, task: str = '') -> List[BackendEntry]:
    """Les backends qui PILOTENT `engine` pour un modèle de `task` — avant que ses
    `SUPPORTED_MODELS` ne tranchent (`resolve_entry`, qui les lit d'ici). Un appelant qui doit
    dire POURQUOI un modèle n'est pas servi y lit le backend qui sert déjà son moteur sans le
    nommer (`tool_api.plan_model_integration`, 2026-11-17) : le geste est alors d'y ajouter le
    modèle, pas d'écrire un second backend du même moteur."""
    if not engine:
        return []
    if entries is None:
        entries = resolvable_entries()
    candidats = [e for e in entries if e.engine == engine]
    contract = TASK_CONTRACTS.get(task or '')
    if candidats and contract and contract[2]:
        kept = [e for e in candidats if _class_lineage(e) is None
                or contract[1] in _class_lineage(e) or e.name == contract[1]]
        if len(kept) < len(candidats):
            logger.debug("[engines] %s / %s : %d backend(s) écarté(s), hors contrat %s", engine,
                         task, len(candidats) - len(kept), contract[1])
        candidats = kept
    if candidats and _is_remote_engine(engine):
        # Le filtre INVERSE, réservé aux moteurs DISTANTS (2026-09-30) : un fournisseur sert
        # toutes ses tâches sous le même moteur (`albert` = chat, embeddings, OCR, parole), donc
        # un backend lié au contrat d'UNE tâche n'y exécute que celle-là. Sans lui, le premier
        # backend distant (transcription) serait « le seul qui déclare ce moteur » pour les
        # modèles de chat du même fournisseur. Généralisé à tous les moteurs, il déplaçait
        # 8 routages mesurés sur le catalogue — dont `imager:qwen-image-edit`, qui perdait son
        # backend (`image-to-image` n'a pas de contrat) : on ne l'étend donc pas.
        # ⚠ Il s'applique AUSSI sans tâche (2026-10-07) : le moteur d'une source multi-tâches ne
        # désigne pas un backend à lui seul — `backend_for_engine('ollama')` rendait le seul
        # backend du moteur (`GlmOcrBackend`) dès qu'il existait, alors que le démon sert d'abord
        # le chat (garde `tests_backend_inventory`, « un porteur hors processus n'est jamais rendu »).
        candidats = [e for e in candidats
                     if not _liant_contracts(e) or (task and task in _liant_contracts(e))]
    return candidats


def resolve_backend(engine: str, model_id: str = '', entries=None, task: str = ''):
    """Classe de backend qui sait exécuter `model_id` avec `engine` — ou None.
    La DÉCISION est `resolve_entry` (statique) ; ici on ne fait qu'importer ce qu'elle a choisi.
    `entries` : le vivier déjà lu (`resolvable_entries()`), pour une résolution en série."""
    entree = resolve_entry(engine, model_id, entries, task=task)
    return _resoudre_classe(entree) if entree is not None else None


def app_backend_entries(app: str) -> List[BackendEntry]:
    """Backends que `app` RÉSOUT réellement, par le lien du catalogue — STATIQUE, dédoublonnés
    par module, triés.

    Le sens du lien (rappelé trois fois au handoff du 07/09) : un backend est lié au MODÈLE,
    l'app appelle SON modèle. Depuis que les classes vivent sous `wama/common/backends/`
    (397cbe25), « les backends de l'app » ne se lisent plus dans son dossier : ils se
    DÉRIVENT — `AIModel.source = app` → `composition.runtime.engine` → `ENGINE` /
    `SUPPORTED_MODELS` du backend. C'est la même dérivation que `backend_for_model`, sans
    l'import. Hors Django ou catalogue vide : liste vide (l'appelant a un repli à lui).
    """
    modeles = _models_by_app().get(app) or []
    if not modeles:
        return []
    entries = resolvable_entries()
    par_module = {}
    from wama.common.utils.model_keys import backend_model_id
    for cle, _ref, engine in modeles:
        e = resolve_entry(engine, backend_model_id(cle), entries)
        if e is not None and e.module:
            par_module.setdefault(e.module, e)
    return [par_module[m] for m in sorted(par_module)]


def app_backend_paths(app: str) -> List[Path]:
    """Fichiers source des backends résolus par `app` (cf. `app_backend_entries`), n'existant
    que s'ils existent sur le disque. Le module absolu se traduit en chemin depuis la racine
    du dépôt — jamais par `find_spec`, qui importerait les paquets parents."""
    import wama
    racine = Path(wama.__file__).resolve().parent.parent
    chemins = []
    for e in app_backend_entries(app):
        p = racine.joinpath(*e.module.split('.')).with_suffix('.py')
        if p.is_file():
            chemins.append(p)
    return chemins


def _resoudre_classe(entree):
    """Import CIBLÉ et TARDIF de la classe d'une entrée. Une levée ne condamne pas l'appelant."""
    if not entree.module or not entree.name:
        return None
    import importlib
    try:
        return getattr(importlib.import_module(entree.module), entree.name, None)
    except Exception as e:
        logger.debug("[engines] %s.%s irrésoluble : %s", entree.module, entree.name, e)
        return None
