"""Vérification AUTOMATISÉE de conformité des apps — confrontation au RÉEL.

Remplace la saisie manuelle des booléens `_conv(...)` d'app_registry par des checks
exécutables (analyse statique du code de chaque app). Organisation par facettes
F1–F8 de `WAMA_APP_GENERATION_ROUTE.md` ; critères issus des conventions
(`WAMA_APP_CONVENTIONS.md`, checklist `TRANSCRIBER_REFERENCE_AUDIT.md §6`) et de
l'audit empirique 2026-07-25 (critères M1–M26).

Chaque check retourne (état, preuve) :
    True      conforme (brique commune consommée)
    'partial' présent mais partiel OU implémentation locale au lieu de la brique
    False     absent / non conforme
    None      non mesurable / N/A pour cette app

Module PUR (stdlib seulement, pas d'import Django) → utilisable par la management
command, les tests nocturnes, ou un hook. Les résultats sont écrits en JSON
(`logs/conformity_report.json`) et fusionnés dans `get_conformity_summary()`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

WAMA_ROOT = Path(__file__).resolve().parents[2]          # wama/


# ── Accès fichiers (cache par app) ────────────────────────────────────────────────

class _AppFiles:
    def __init__(self, app: str):
        self.app = app
        self.root = WAMA_ROOT / app
        self._cache: dict[str, str] = {}
        self._backend_paths: list[Path] | None = None

    def _read(self, path: Path) -> str:
        key = str(path)
        if key not in self._cache:
            try:
                self._cache[key] = path.read_text(encoding='utf-8', errors='replace')
            except OSError:
                self._cache[key] = ''
        return self._cache[key]

    def glob(self, pattern: str) -> list[Path]:
        if not self.root.is_dir():
            return []
        return sorted(p for p in self.root.glob(pattern) if p.is_file())

    def find(self, patterns: list[str], regex: str) -> str | None:
        """Première occurrence de `regex` dans les fichiers matchant `patterns`.
        Retourne une preuve 'chemin/relatif:ligne' ou None.

        UNE seule implémentation avec `find_code` depuis le 2026-09-08 (`_find_in`) : les
        deux avaient divergé sur la mise en forme de la preuve — `find` levait sur un
        fichier hors de `wama/` (racine imposée par un harnais de test), `find_code` non.
        """
        return self._find_in([p for pattern in patterns for p in self.glob(pattern)], regex)

    def text(self, patterns: list[str]) -> str:
        return '\n'.join(self._read(p) for pattern in patterns for p in self.glob(pattern))

    def find_code(self, patterns: list[str], regex: str) -> str | None:
        """Comme `find`, mais les COMMENTAIRES sont neutralisés avant la recherche.

        POURQUOI (mesuré le 2026-08-19). `find` est un regex brut sur le texte : le critère
        `inspector_adapters` était VERT pour imager parce que son `apps.py` portait la ligne
        `# NB : PAS de register_app_preview pour l'instant` — un commentaire qui disait
        exactement le CONTRAIRE de ce que le critère concluait. Une grille qu'un commentaire
        peut faire mentir ne mesure pas, elle devine. Les numéros de ligne restent justes :
        on remplace le commentaire par des espaces, on ne le supprime pas.
        """
        return self._find_in([p for pattern in patterns for p in self.glob(pattern)], regex, code=True)

    def _find_in(self, paths: list[Path], regex: str, code: bool = False) -> str | None:
        rx = re.compile(regex)
        for path in paths:
            text = self._read(path)
            if code:
                text = _sans_commentaires(text, path.suffix)
            m = rx.search(text)
            if m:
                line = text.count('\n', 0, m.start()) + 1
                try:
                    rel = path.relative_to(WAMA_ROOT).as_posix()
                except ValueError:              # fichier hors de wama/ (harnais de test)
                    rel = path.as_posix()
                return f"{rel}:{line}"
        return None

    def code_paths(self) -> list[Path]:
        """Les `.py` de l'app qui S'EXÉCUTENT en production — sans ses tests ni ses scénarios
        nocturnes. Un harnais qui cite `BaseModelBackend` n'est pas un backend qui le porte
        (preuves fausses du 08/09 : `reader/tests_table_transformer.py`,
        `enhancer/nightly_scenarios.py`)."""
        return [p for p in self.glob('**/*.py')
                if not p.name.startswith('tests') and not p.name.startswith('nightly_')]

    # ── Les BACKENDS de l'app — RÉSOLUS, plus lus dans son dossier (2026-09-08) ──────────
    #
    # Depuis `397cbe25`, aucune app ne porte de classe de backend chez elle : les 35 classes
    # vivent sous `wama/common/backends/`, et une app appelle SON modèle, dont le catalogue
    # résout le backend. Les critères F4 qui lisaient `wama/<app>/**/*.py` (REQUIRED_PACKAGES,
    # BaseModelBackend, cache_dir=, sondes VRAM) ont donc ROUGI sur 10 apps en une nuit sans
    # qu'une seule ait perdu quoi que ce soit — remesure du 08/09 : `backend_packages` 0/10,
    # `hf_cache_isolation` 🔶 9/10. C'est un défaut d'INSTRUMENT, la 5ᵉ occurrence du précédent
    # `btn_order` / `status_vocab` / `batch_card_common` / `hf_cache_isolation` : *un critère
    # doit SUIVRE la règle qu'il mesure quand elle change*.
    #
    # Deux sources, dans cet ordre, UNION des deux :
    #   1. le LIEN DU CATALOGUE (`backend_inventory.app_backend_paths`) — la vérité de
    #      l'exécution, statique (AST), mais qui suppose un catalogue peuplé ;
    #   2. les modules de `wama.common.backends` que le CODE de l'app nomme (imports) — repli
    #      sans base (tests, arbre nu), et complément pour les backends-fonctions
    #      (`ai_upscaler`, `audio_enhancer`) qu'aucun modèle ne route.
    # Ni `base.py` ni `manager.py` : ce sont le contrat et le registre, pas un backend.

    _IMPORT_COMMUN = re.compile(
        r'(?m)^\s*from\s+wama\.common\.backends(?:\.([A-Za-z_][\w]*))?\s+import\s+([^\n]+)')
    #: Import d'un module FRÈRE depuis un backend du substrat (`from .tts_base import …`).
    _IMPORT_FRERE = re.compile(
        r'(?m)^\s*from\s+(?:\.|wama\.common\.backends\.)([A-Za-z_][\w]*)\s+import')

    def backend_paths(self) -> list[Path]:
        """Fichiers des backends que cette app RÉSOUT (voir le bloc ci-dessus). Mémoïsé."""
        if getattr(self, '_backend_paths', None) is not None:
            return self._backend_paths
        trouves: dict[str, Path] = {}
        try:
            from wama.common.services.backend_inventory import app_backend_paths
            for p in app_backend_paths(self.app):
                trouves[p.stem] = p
        except Exception:                       # module pur : hors Django on garde le repli
            pass
        dossier = WAMA_ROOT / 'common' / 'backends'
        for path in self.glob('**/*.py'):
            if path.name.startswith('tests'):
                continue                        # un test cite un backend, il ne l'exécute pas
            texte = _sans_commentaires(self._read(path), '.py')
            for m in self._IMPORT_COMMUN.finditer(texte):
                noms = [m.group(1)] if m.group(1) else [
                    n.strip().split(' ')[0] for n in m.group(2).strip('() ').split(',')]
                for nom in noms:
                    if nom in ('base', 'manager', '') or nom in trouves:
                        continue
                    fichier = dossier / f'{nom}.py'
                    if fichier.is_file():
                        trouves[nom] = fichier
        # 3. Les BASES MÉTIER dont ces backends dérivent (`detection_base`, `tts_base`,
        #    `image_generation_base`, `speech_to_text_base`) : c'est ELLES qui nomment
        #    `BaseModelBackend`, pas le backend concret. Sans cette fermeture, l'anonymizer
        #    (anonymize → DetectionBackend → BaseModelBackend) sortait « aucun backend ne
        #    dérive du contrat » (mesuré le 08/09, juste après le 1ᵉʳ recalibrage). Même
        #    fermeture transitive que `backend_inventory._class_backends`, en fichiers.
        a_voir = list(trouves.values())
        while a_voir:
            texte = _sans_commentaires(self._read(a_voir.pop()), '.py')
            for m in self._IMPORT_FRERE.finditer(texte):
                nom = m.group(1)
                fichier = dossier / f'{nom}.py'
                if nom not in trouves and nom not in ('base', 'manager') and fichier.is_file():
                    trouves[nom] = fichier
                    a_voir.append(fichier)
        self._backend_paths = [trouves[k] for k in sorted(trouves)]
        return self._backend_paths

    def find_py(self, regex: str, code: bool = False) -> str | None:
        """`regex` dans le code de l'app PUIS dans ses backends résolus — la surface que les
        critères F4 doivent lire depuis l'externalisation. Preuve = 1ʳᵉ occurrence.
        Le code de l'app sans ses tests ni ses scénarios (`code_paths`) : jusqu'au 2026-11-03,
        `hf_cache_isolation` de l'imager et du synthesizer était vert par la DOCSTRING d'un test
        (`imager/tests.py:344`, `synthesizer/tests.py:719`) — un harnais n'est pas une preuve."""
        own = self._find_in(self.code_paths(), regex, code=code)
        return own or self._find_in(self.backend_paths(), regex, code=code)


def _sans_commentaires(text: str, suffixe: str) -> str:
    """Le code sans ses commentaires, positions gardées : le faux POSITIF d'un commentaire qui
    déclare l'absence de la brique qu'on cherche est bien plus grave qu'un faux négatif. Une seule
    lecture pour tout le dépôt, `mecanismes_scan.code_only` (2026-10-20 : la grille avait la sienne,
    la composition des briques UI une seconde) — ses pièges vécus y sont : la ligne `//` qui cite
    `image/*` (2026-09-08), le `<script>` en ligne d'un gabarit (2026-10-13)."""
    from wama.common.services.mecanismes_scan import code_only
    return code_only('x' + suffixe, text)


TEMPLATES = ['templates/**/*.html']
JS = ['static/**/*.js']
VIEWS = ['views.py', 'views/*.py']
MODELS = ['models.py', 'models/*.py']
TASKS = ['tasks.py', 'workers.py', 'tasks/*.py']
URLS = ['urls.py']
APPS_PY = ['apps.py']
CARD_TPL = ['templates/**/*card*.html', 'templates/**/index.html', 'templates/**/media_table.html']
PY = ['**/*.py']

#: Le préfixe de routes d'un DOMAINE devant un nom de vue (`audio_delete`), en expression régulière :
#: ceux que les domaines DÉCLARENT (`app_modes.route_prefixes`) — `audio_` était écrit en dur dans
#: quatre critères (2026-11-12, `ROUTE §11 #42` ⑥). `_ROUTE_PREFIX` : facultatif ; `…_REQUIRED` : exigé.
from wama.common.utils.app_modes import route_prefixes as _route_prefixes  # noqa: E402

_ROUTE_PREFIX_REQUIRED = ('(?:' + '|'.join(re.escape(p) + '_' for p in _route_prefixes()) + ')'
                          if _route_prefixes() else '(?!)')
_ROUTE_PREFIX = _ROUTE_PREFIX_REQUIRED + '?'
PARAMS = ['params.py']


# ── Critères ─────────────────────────────────────────────────────────────────────

@dataclass
class Criterion:
    key: str          # clé du rapport ; si égale à une clé `_conv`, ÉCRASE la valeur déclarée
    facette: str      # F1..F8 (route)
    label: str
    fn: object        # callable(_AppFiles) -> (state, evidence)
    #: JONCTION avec le registre des mécanismes (décision Fabien 19/08, Q1) — clé de
    #: `common/mecanismes.py`. Le registre est la SOURCE, la grille l'EXPLOITE : ce champ dit
    #: quel mécanisme transversal ce critère vérifie. Sens choisi par la CARDINALITÉ : un
    #: critère vérifie 0 ou 1 mécanisme, un mécanisme peut être couvert par plusieurs critères
    #: (`param_schema` en a 4). '' = critère qui ne vérifie aucune brique commune (convention
    #: de gabarit, champ de modèle…) — c'est légitime, et ça reste lisible.
    #: LU PAR `mecanismes_scan.mechanisms_without_criterion()` (mécanisme de niveau app que RIEN ne
    #: vérifie) et `orphan_criteria()` (clé mal orthographiée = liaison silencieusement
    #: inerte, le pire des deux mondes).
    mechanism: str = ''
    #: Clés DÉCLARÉES de `_conv(...)` que ce critère MESURE sous un autre nom (2026-10-16) — la
    #: page `/apps/` ne les compte plus (`app_registry._measured_conformity`) : un booléen écrit à
    #: la main ne peut plus dire autre chose que la mesure. Ex. `download_wiring` couvre
    #: `download_btn` et `multi_format_download` (la forme du ⬇ dérive de `export_formats`).
    covers: tuple = ()


def _present(f: _AppFiles, patterns, regex, label_ok=None, code=False):
    ev = f.find_code(patterns, regex) if code else f.find(patterns, regex)
    return (True, ev) if ev else (False, None)


def _route_by_factory(f: _AppFiles, route, factory: str):
    """Une route d'app servie par la brique COMMUNE : la route existe (`urls.py`) ET les vues
    appellent la brique `factory` (son nom ; commentaires neutralisés). PARTIEL : la route sans la
    brique — la vue est écrite à la main. Le défaut des critères « le mot est présent »
    (2026-11-02) : onze vues `card_html` et sept gabarits batch écrits à la main passaient vert
    sur leur seule route."""
    route_ev = f.find(URLS, route)
    if not route_ev:
        return False, None
    built = f.find_code(VIEWS, rf'\b(?:{factory})\(')
    if built:
        return True, built
    return 'partial', f"route {route_ev}, vue écrite à la main (brique : `{factory}`)"


def _tool_api_triad(f: _AppFiles):
    # Registre RUNTIME (les clés effectivement exposées) : depuis la marche A4, une partie
    # des triades est CONSTRUITE à l'import (`TRIAD_SPECS` + `_register_triads()`) — le
    # littéral du fichier ne dit plus la vérité, seule l'exposition réelle compte.
    try:
        from wama.tool_api import TOOL_REGISTRY
    except Exception as e:
        return False, f'import tool_api impossible : {e!r}'
    keys = [f'add_to_{f.app}', f'start_{f.app}', f'get_{f.app}_status']
    found = [k for k in keys if k in TOOL_REGISTRY]
    if len(found) == 3:
        return True, f"tool_api.py TOOL_REGISTRY ({', '.join(keys)})"
    if found:
        missing = [k for k in keys if k not in found]
        return 'partial', f"tool_api.py: manquent {', '.join(missing)}"
    return False, None


def _shareable_models(f: _AppFiles):
    """
    Les modèles de card/batch héritent-ils de `ScopedVisibility` ?

    C'est la CONDITION du partage (PROFILES_PERMISSIONS §7) : sans le mixin, aucune card n'est
    partageable et le mécanisme reste inerte — ce qui lui est arrivé pendant des mois, adopté
    par 2 modèles seulement. Mesuré ici pour que l'adoption ne repose plus sur la bonne volonté.

    `partial` si un seul modèle l'a adopté : la file étant construite à partir des BATCHES
    (`batch_common.build_batches_list`), une card partagée sans son batch n'apparaît pas.
    """
    text = f.text(MODELS)
    n = len(re.findall(r'class\s+\w+\([^)]*ScopedVisibility', text))
    if n == 0:
        return False, None
    ev = f.find(MODELS, r'class\s+\w+\([^)]*ScopedVisibility')
    return (True, ev) if n >= 2 else ('partial', f"{ev} (1 seul modèle : card OU batch)")


def _scoped_reads(f: _AppFiles):
    """
    Les chemins de LECTURE passent-ils par les accès NOMMÉS (`visible_or_404` / `visible_to`) ?

    Un `get_object_or_404(Model, pk=pk, user=user)` écrit machinalement dans une nouvelle vue
    désactive le partage pour cette route — sans erreur, sans test rouge, sans trace. Ce critère
    rend l'oubli visible (PROFILES_PERMISSIONS §7.4).

    Depuis le 2026-11-02 la lecture d'un élément de file est celle des FABRIQUES (`make_card_view`
    lit par `visible_or_404`, comme les gestes de `make_item_views` et `make_progress_views`) : six
    apps n'en avaient plus d'écrite à la main, et rougissaient de l'avoir confiée à la brique.
    """
    state, evidence = _present(f, VIEWS, r'visible_or_404|objects\.visible_to\(')
    if state is True:
        return state, evidence
    factory = f.find_code(VIEWS, r'\bmake_card_view\(')
    if factory:
        return True, f"{factory} (lecture par la fabrique : `visible_or_404`)"
    return state, evidence


def _factory_kwarg(factory: str, kwarg: str) -> str:
    """Motif : l'appel à `factory(` reçoit `kwarg=` — cherché dans le BLOC de l'appel (jusqu'à la
    ligne qui le ferme, `)` en tête), pour qu'une parenthèse d'argument (`lambda d: f(d)`) ne le
    coupe pas."""
    return rf'(?s)\b{factory}\((?:(?!\n\)).)*?\b{kwarg}\s*='


def _user_scope(f: _AppFiles):
    """
    Les requêtes des vues sont-elles bornées au compte (scope des données) ?

    Depuis le 2026-11-06 les vues GÉNÉRÉES ne filtrent plus rien elles-mêmes : les gestes d'une
    card sont ceux de `make_item_views` (R218), qui lit l'élément par le compte que la vue lui
    passe (`get_user=`) — `visible_or_404`, `editable_or_404`, `filter(user=user)`
    (`item_views.py`). Le motif seul (`user = request.user`, `user=user`) ne les voyait plus : les
    douze apps du bac à sable rougissaient d'avoir confié le scope à la brique, preuves vides.
    """
    state, evidence = _present(f, VIEWS, r'user\s*=\s*(request\.user|self\.request\.user|user)\b')
    if state is True:
        return state, evidence
    factory = f.find_code(VIEWS, _factory_kwarg('make_item_views', 'get_user'))
    if factory:
        return True, f"{factory} (scope par la fabrique : `get_user` → `visible_or_404` / `editable_or_404`)"
    return state, evidence


def _takes_no_input(app: str) -> bool:
    """L'app déclare-t-elle ne RIEN prendre (`app_registry.takes_no_input`, 2026-12-26) ? Une voie
    d'arrivée ne la concerne pas, et ses types d'entrée, déclarés vides, ne manquent pas."""
    from wama.common.app_registry import APP_CATALOG, takes_no_input
    return takes_no_input(APP_CATALOG.get(app) or {})


def _url_ingest(f: _AppFiles):
    if _takes_no_input(f.app):
        return None, None
    ev = f.find(MODELS, r'WAMA_INGEST')
    if ev:
        return True, ev
    ev = f.find(MODELS, r'source_url')
    if ev:
        return 'partial', f"{ev} (source_url local, pas WAMA_INGEST/ensure_local_input)"
    return False, None


def _batch_import(f: _AppFiles):
    # Le script vient du socle JS d'app (`_app_scripts.html`, adopté 10/10 le 2026-10-03) :
    # avant, chaque gabarit posait sa balise, et le critère ne lisait que celle-là.
    js = f.find(TEMPLATES, r'batch-import\.js|_app_scripts\.html')
    srv = f.find(VIEWS + ['utils/*.py'], r'batch_parsers|parse_unified_batch|parse_media_list_batch')
    if js and srv:
        return True, f"{js} + {srv}"
    if js or srv:
        return 'partial', js or srv
    return False, None


def _inspector_adapters(f: _AppFiles):
    """Adapters preview + detail — mesurés au REGISTRE RUNTIME, plus au texte d'`apps.py`.

    Durci le 2026-08-19 (Q4 Fabien : « pas simplement ça y est ou pas, mais est-ce que c'est
    proprement intégré »). Le grep textuel déclarait imager conforme à cause d'un COMMENTAIRE
    (`# NB : PAS de register_app_preview…`) ; le registre, lui, ne peut pas mentir : il dit ce
    qui est EFFECTIVEMENT enregistré au démarrage. Même précédent que `_tool_api_triad`.
    Repli sur le texte (sans commentaires) si Django n'est pas chargé — le module reste
    utilisable hors runtime.
    """
    try:
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.preview_utils import PreviewRegistry
        prev = PreviewRegistry.is_registered(f.app)
        det = DetailRegistry.is_registered(f.app)
        preuve = f"registre runtime : preview={'oui' if prev else 'non'}, detail={'oui' if det else 'non'}"
        if prev and det:
            return True, preuve
        if prev or det:
            return 'partial', preuve
        return False, preuve
    except Exception:
        prev = f.find_code(APPS_PY, r'register_app_preview|PreviewRegistry\.register')
        det = f.find_code(APPS_PY, r'register_app_detail')
        if prev and det:
            return True, f"{prev} + detail (texte : registre non chargé)"
        if prev or det:
            return 'partial', prev or det
        return False, None


def _card_gear(f: _AppFiles):
    """Les `data-*` du gear ⚙ viennent-ils de la brique `card_gear` (dérivés du schéma) ?

    Contrat : le modèle d'item expose `gear_data` construit par `common/utils/card_gear.py`, et
    la card émet `{% for k, v in <item>.gear_data.items %}`. Écrire ces attributs à la main
    marche… jusqu'à ce qu'un paramètre soit ajouté au schéma sans être reporté dans le gabarit —
    c'est le mode de panne que la brique supprime. `partial` quand la card écrit encore une
    série de `data-*` à la main : la modale se remplit, mais elle a cessé de suivre le schéma.
    """
    brique = f.find_code(MODELS, r'from wama\.common\.utils\.card_gear import|card_gear\.gear_data')
    if brique:
        return True, brique
    # `partial` = des data-* de PARAMÈTRES écrits à la main. On soustrait les data-* de
    # structure que TOUTE card porte (id, statut, aperçu…) : sans ce filtre la preuve
    # pointait sur `data-id` et accusait à tort une app dont le gear ne porte aucun réglage.
    structure = {'id', 'status', 'domain', 'preview-url', 'card-preview', 'player-id',
                 'duplicate-url', 'estimated-seconds', 'media-name', 'eta-ids', 's', 'layout'}
    texte = '\n'.join(_sans_commentaires(f._read(p), p.suffix)
                      for pattern in CARD_TPL for p in f.glob(pattern))
    noms = {m for m in re.findall(r'data-([\w-]+)="\{[\{%]', texte)} - structure
    if len(noms) >= 3:
        preuve = f.find_code(CARD_TPL, rf'data-{re.escape(sorted(noms)[0])}="')
        return 'partial', (f"{preuve} — {len(noms)} data-* de paramètres écrits à la main "
                           f"({', '.join(sorted(noms)[:4])}…), hors brique card_gear")
    return False, "aucun data-* de paramètre sur le gear (ni brique, ni écriture manuelle)"


def _card_preview_hydratee(f: _AppFiles):
    """Aperçu DANS la card via le mécanisme commun n°30.

    Contrat (2026-11-18) : la card inclut L'HÔTE COMMUN (`common/_card_preview.html`), monté
    par l'afficheur de faces (`WamaMediaPreview.mountCardFaces`, `media-preview.js`) — Entrée,
    Pendant, Sortie et les faces des process, rendues mime-driven. `partial` = un hôte écrit à la
    main (`data-card-preview`, la forme d'avant, posée seulement une fois la sortie produite), ou
    le propre `<img>`/`<video>` de résultat de la card : ça s'affiche, mais chaque app redécide de
    ce qu'elle montre et les corrections ne profitent qu'à elle.
    """
    commun = f.find_code(CARD_TPL, r'common/_card_preview\.html')
    if commun:
        return True, commun
    hand = f.find_code(CARD_TPL, r'data-card-preview=')
    if hand:
        return 'partial', f"{hand} (hôte d'aperçu écrit à la main, hors hôte commun)"
    maison = f.find_code(CARD_TPL, r'<(?:img|video|audio)[^>]+(?:output|result|generated)')
    if maison:
        return 'partial', f"{maison} (markup de résultat propre à l'app, hors mécanisme n°30)"
    return False, None


def _inspector_detail_wired(f: _AppFiles):
    """Le volet REFLÈTE-t-il la card sélectionnée (sections Entrée / Réglages / Sortie) ?

    Deux conditions, et il FAUT les deux — c'est la panne d'imager du 19/08 : l'adapter detail
    était enregistré depuis un mois, mais la card ne portait pas `data-preview-url`, dont
    `WamaInspector.fillDetail` DÉRIVE l'URL `/detail/`. Résultat : card sélectionnable, volet
    muet, et aucun critère pour le voir. La registration est lue au registre runtime, l'attribut
    dans le gabarit (hors commentaires).
    """
    attr = f.find_code(CARD_TPL, r'data-preview-url')
    try:
        from wama.common.utils.detail_registry import DetailRegistry
        enregistre = DetailRegistry.is_registered(f.app)
    except Exception:
        enregistre = bool(f.find_code(APPS_PY, r'register_app_detail'))
    if attr and enregistre:
        return True, f"{attr} + adapter detail enregistré"
    if enregistre and not attr:
        return 'partial', "adapter detail enregistré, mais aucune card ne porte data-preview-url (volet muet)"
    if attr and not enregistre:
        return 'partial', f"{attr} sans adapter detail (le volet n'a rien à afficher)"
    return False, None


def _eta_seeded(f: _AppFiles):
    # `run_item_task` (brique task_skeleton, A2) fait le record_run pour la glu qui déclare `eta`.
    rec = f.find(TASKS, r'record_run|run_item_task')
    # L'estimation a deux formes : l'appel direct, ou le triplet DÉCLARÉ à la fabrique des vues de
    # progression (`make_progress_views(eta_for=…)`, 2026-10-03), qui fait l'appel elle-même. Sans
    # la seconde, le critère rougissait les huit apps portées — un critère en retard d'un
    # mécanisme pousse vers l'ancienne forme. Troisième forme (2026-10-05) : l'ETA DÉCLARÉE par
    # chaque process du pipeline (`ProcessSpec(eta=…)`), que la vue additionne
    # (`process_runs.launch_eta`) — les sept apps à pipeline n'ont plus de crochet dans la vue.
    est = (f.find(VIEWS, r'\bestimate\(|\beta_for=')
           or f.find(['function_specs.py'], r"\beta\s*=\s*'[\w.]+:\w+'"))
    if rec and est:
        return True, f"{rec} + {est}"
    if rec or est:
        return 'partial', rec or est
    return False, None


_START_DEF = re.compile(r'^def\s+((?:re)?start\w*|batch_start\w*)\s*\(', re.M)
_LOCK = re.compile(r'begin_processing|select_for_update|cache\.add\(')  # cache.add = verrou atomique (pattern anonymizer)


def _anti_race(f: _AppFiles):
    """CHAQUE vue de démarrage (start/restart/start_all/batch_start) qui enfile une
    tâche (.delay) doit verrouiller (begin_processing OU select_for_update)."""
    results, evid = [], []
    for pattern in VIEWS:
        for path in f.glob(pattern):
            text = path.read_text(encoding='utf-8', errors='replace')
            rel = path.relative_to(WAMA_ROOT).as_posix()
            defs = list(_START_DEF.finditer(text))
            for i, m in enumerate(defs):
                end = defs[i + 1].start() if i + 1 < len(defs) else len(text)
                # borne aussi sur la prochaine def quelconque
                nxt = re.search(r'^def\s+\w+', text[m.end():end], re.M)
                body_end = m.end() + nxt.start() if nxt else end
                body = text[m.start():body_end]
                if '.delay(' not in body and 'apply_async' not in body:
                    continue  # pas une vue d'enfilement
                line = text.count('\n', 0, m.start()) + 1
                ok = bool(_LOCK.search(body))
                results.append(ok)
                if not ok:
                    evid.append(f"{rel}:{line} {m.group(1)}() SANS verrou")
    # La fabrique des vues de lancement (`item_views.make_item_views`, 2026-10-29) verrouille par
    # construction (`begin_processing`) : une app portée n'a plus de corps `def start…` à lire, et
    # sans cette ligne le critère la déclarait « non applicable » — aveugle, pas vert.
    factory = f.find_code(VIEWS, r'\bmake_item_views\(')
    if factory:
        results.append(True)
    if not results:
        return None, None  # aucune vue de démarrage détectée (spécificité)
    if all(results):
        return True, (f"{factory} (fabrique) + " if factory else '') + \
            f"{len(results)} vue(s) de démarrage verrouillée(s)"
    if any(results):
        return 'partial', ' ; '.join(evid[:3])
    return False, ' ; '.join(evid[:3])


def _toast(f: _AppFiles):
    toast = f.find(JS, r'WamaApp\.toast')
    alert_ev = f.find(JS, r'(?<![.\w])alert\(')
    if toast and not alert_ev:
        return True, toast
    if toast and alert_ev:
        return 'partial', f"alert() résiduel: {alert_ev}"
    return False, alert_ev


def _queue_entry(f: _AppFiles):
    """L'entrée de file (card seule OU lot) vient-elle de la brique commune ?

    ⚠⚠ LA PORTE `build_batches_list` A ÉTÉ RETIRÉE le 2026-09-09, et c'est une correction
    d'INSTRUMENT, pas un assouplissement. Elle disait : « le partial lit
    `batch_info.items[].elem`, alias posé par `build_batches_list` ; une app qui construit sa
    file À LA MAIN ne peut donc pas l'adopter ». Le converter — l'app même que cette porte
    exemptait, nommément, depuis le 2026-08-25 — vient de l'adopter **sans** appeler la
    brique : l'alias `elem` n'appartient pas à `build_batches_list`, c'est un CONTRAT de
    gabarit que l'app peut honorer elle-même (ici `_decorate_job` pose `job.elem = job`, la
    FK étant directe — liaison et élément coïncident).

    La prémisse était donc fausse, et son effet ne l'était pas à moitié : elle rendait le
    critère NON APPLICABLE là où il y avait un vrai reste-à-faire, puis l'aurait laissé
    non applicable une fois le travail FAIT — une adoption réelle invisible de la grille.
    *Une exemption qui nomme une app est une hypothèse sur cette app ; le jour où l'app la
    dément, c'est l'exemption qui tombe, pas le constat.*

    Ce qui reste gardé, et suffit : une app SANS file à lots n'a pas d'objet ici (None).
    La FILE commune (`common/_queue.html`, 2026-10-20) inclut l'entrée : l'inclure la prouve.
    """
    trouve = f.find(TEMPLATES, r"common/_queue(?:_entry)?\.html")
    if trouve:
        return True, trouve
    # A-t-elle seulement une file à lots ? Sinon le critère n'a pas d'objet.
    if not f.find(TEMPLATES, r'batch-group|_batch_card\.html'):
        return None, None
    return False, "bloc `card seule / lot` encore écrit dans le gabarit d'app"


def _eta_batch(f: _AppFiles):
    """La card MÈRE d'un lot affiche-t-elle l'ETA agrégée de ses éléments ?

    Mesuré depuis le 2026-10-16 — c'était un booléen DÉCLARÉ (`_conv(eta_batch=…)`), et il
    mentait deux fois : l'avatarizer déclaré vrai ne transmettait aucun `eta_ids` à sa card de
    lot, le synthesizer les transmettait en LISTE (`"[12, 13]"`, que `wama-eta.js` ne découpe
    pas). La card commune lit `batch_info.eta_ids` (CSV) ; la ligne de lot le porte quand elle
    vient de `build_batches_list`, ou de l'app qui construit ses lignes elle-même (converter,
    clé étrangère directe) à condition de l'y poser en CSV.
    """
    if not f.find(TEMPLATES, r'batch-group|_batch_card\.html|common/_queue(?:_entry)?\.html'):
        return None, None          # pas de file à lots : rien à agréger
    entry = f.find(TEMPLATES, r'common/_queue(?:_entry)?\.html|common/_batch_card\.html')
    if not entry:
        return False, "card de lot écrite dans le gabarit d'app (pas la card commune)"
    # Le CODE, pas les commentaires (`find_code`) : un commentaire qui raconte l'ancienne liste
    # ne doit pas rougir l'app qui l'a retirée.
    as_list = f.find_code(VIEWS, r"""['"]eta_ids['"]\s*:\s*\[""")
    if as_list:
        return False, f"`eta_ids` posé en LISTE ({as_list}) : la card attend un CSV"
    rows = (f.find_code(VIEWS, r'build_batches_list\(')
            or f.find_code(VIEWS, r"""['"]eta_ids['"]\s*:\s*','\.join"""))
    if rows:
        return True, rows
    return False, "aucune ligne de lot ne porte `eta_ids` (ni `build_batches_list`, ni CSV posé)"


def _output_settings(f: _AppFiles):
    """Les réglages de SORTIE communs (format, qualité, agrandissement) s'appliquent-ils par le
    process « Sortie » commun (`output_process.output_spec`) ?

    Mesuré depuis le 2026-10-16 — c'était `cross_app_options`, un booléen DÉCLARÉ qui portait deux
    sens sous un nom : chez les apps, « select `output_format` + conversion en ligne » ; au
    converter, l'inverse (il appelle l'enhancer). Applicabilité LUE au schéma, sans nommer d'app :
    une app dont le schéma déclare les réglages de sortie COMMUNS (`output_format_params…`,
    `keep_size_param`) doit les appliquer par le process commun ; une app qui n'en déclare pas
    (texte rendu au téléchargement, converter dont le format EST le process) n'a rien à appliquer.
    """
    # Les bâtisseurs de paramètres, OU le vocabulaire commun lu directement (`get_output_formats`,
    # `get_output_qualities`) — l'anonymizer, bi-domaine, compose ses optgroups ainsi.
    declared = f.find_code(PARAMS, r'\b(output_format_params(?:_for_app)?|keep_size_param'
                                   r'|get_output_formats|get_output_qualities)\s*\(')
    if not declared:
        return None, None
    applied = f.find_code(['function_specs.py'], r'\boutput_spec\s*\(')
    if applied:
        return True, applied
    return False, f"réglages de sortie déclarés ({declared}) sans process « Sortie » (`output_spec`)"


def _settings_profiles(f: _AppFiles):
    """L'app offre-t-elle des PROFILS de réglages (sauver la configuration, la réappliquer) ?

    Mesuré depuis le 2026-10-16 (c'était `save_profile`, déclaré). Capacité OPTIONNELLE — une app
    sans profils n'est pas en défaut (None). Seul le converter en a aujourd'hui
    (`profile_list/save/delete`) ; le portage au commun puis l'adoption sont tracés par
    `ROADMAP §22.5` — ce critère lira alors la fabrique commune.
    """
    routed = f.find_code(URLS, r"name=['\"]profile_(?:list|save)['\"]")
    return (True, routed) if routed else (None, None)


def _pipeline_declared(f: _AppFiles):
    """L'app déclare-t-elle son PIPELINE de process par la brique (`register_app_pipeline`) ?
    Mesuré depuis le 2026-10-17 (`ROUTE §10.6`) : les dix apps le font, rien ne le gardait."""
    found = f.find_code(['function_specs.py'], r'\bregister_app_pipeline\s*\(')
    return (True, found) if found else (False, "aucun pipeline déclaré (`function_specs.py`)")


def _media_paths(f: _AppFiles):
    """Chaque champ fichier range ses médias par un assistant COMMUN de chemins
    (`media_paths` : `upload_to_user_input/output`, `UploadToUserPath`, `UploadToSystemAssetPath`)
    — un `upload_to` écrit à la main recrée un second plan de rangement (mesuré 2026-10-17 :
    aucun dans les dix apps).

    L'assistant peut être nommé par son module (`wama.common.utils.media_paths.UploadToUserPath(…)`) :
    c'est la forme que le sérialiseur des migrations rend, celle du `models.py` GÉNÉRÉ d'une jumelle
    (`models_gen`, « sérialiseur des migrations à l'extraction »). Le motif ne la voyait pas, et cinq
    jumelles rougissaient en rangeant leurs médias par l'assistant commun (mesuré le 2026-11-06)."""
    helpers = (r'(?:wama\.common\.utils\.media_paths\.)?'
               r'(?:upload_to_user_input|upload_to_user_output|UploadToUserPath|UploadToSystemAssetPath)')
    any_field = f.find_code(MODELS, r'\bupload_to\s*=')
    if not any_field:
        return None, None          # aucun champ fichier : rien à ranger
    hand = f.find_code(MODELS, rf'\bupload_to\s*=\s*(?!{helpers}\b)')
    if hand:
        return False, f"`upload_to` hors des assistants communs ({hand})"
    return True, any_field


def _static_versioning(f: _AppFiles):
    """Les JS/CSS de l'app sont chargés par `{% static_v %}` (cache-busting), jamais par un
    `{% static %}` nu — sinon le navigateur garde l'ancien fichier après une mise à jour.
    Mesuré depuis le 2026-10-17 : les dix apps s'y tiennent."""
    plain = f.find(TEMPLATES, r"""\{%\s*static\s+['"][^'"]+\.(?:js|css)['"]""")
    if plain:
        return False, f"`{{% static %}}` nu sur un JS/CSS ({plain})"
    versioned = f.find(TEMPLATES, r'\{%\s*static_v\s')
    return (True, versioned) if versioned else (None, None)


def _fm_notify(f: _AppFiles):
    """Le gestionnaire de fichiers est prévenu par les briques COMMUNES — l'app ne répète pas le
    signal « sortie créée » que la barre globale émet déjà (`wama-global-progress.js` →
    `media:processed`). Mesuré depuis le 2026-10-17 : six apps le recopiaient, retirés."""
    copy = f.find_code(JS, r'\bWamaFM\s*\.\s*processed\s*\(')
    if copy:
        return False, f"`WamaFM.processed()` recopié ({copy}) — la barre globale l'émet"
    mounted = f.find(TEMPLATES, r'common/_global_progress\.html')
    return (True, mounted) if mounted else (False, "barre globale absente : rien n'émet la fin")


_QUEUE_BAR_INCLUDE = re.compile(
    r"\{%\s*include\s+'common/_queue_(?:toolbar|actions)\.html'\s+with\s+(?P<args>.*?)%\}", re.S)
#: La FILE commune (2026-10-20) : elle DÉRIVE les URLs de sa barre et tire les ids de ses trois
#: boutons de `queue_id` (`<queue_id>-start-all`, `-clear-all`, `-download-all`).
_QUEUE_PIECE_INCLUDE = re.compile(
    r"\{%\s*include\s+'common/_queue\.html'\s+with\s+(?P<args>.*?)%\}", re.S)
_QUEUE_PIECE_IDS = ('-start-all', '-clear-all', '-download-all')
_INCLUDE_ARG = re.compile(r"(\w+)=('[^']*'|\"[^\"]*\"|[\w.]+)")


def _app_js_reads_id(f: _AppFiles, ident: str) -> str | None:
    """Le JS de l'app nomme-t-il cet id (preuve `fichier:ligne`) — hors de la seule forme
    permise, la DÉCLARATION à la barre globale commune (`download: '<id>'`, ⬇ d'une file de
    domaine) ? Commentaires neutralisés."""
    rx = re.compile(rf"""['"#]{re.escape(ident)}['"]""")
    for path in f.glob(JS[0]):
        code = _sans_commentaires(f._read(path), '.js')
        for m in rx.finditer(code):
            start = code.rfind('\n', 0, m.start()) + 1
            if re.search(r'\bdownload\s*:\s*$', code[start:m.start()]):
                continue
            rel = path.relative_to(f.root).as_posix() if path.is_relative_to(f.root) else path.as_posix()
            return f"{f.app}/{rel}:{code.count(chr(10), 0, m.start()) + 1}"
    return None


def _queue_zip_common(f: _AppFiles):
    """Le ZIP de la FILE (`download_all`) est la vue de la fabrique commune
    (`make_progress_views` → `download_all`), jamais une vue écrite dans l'app.

    Mesuré depuis le 2026-10-17 ; ce critère ne lisait que la ROUTE (`download_all` dans les
    urls) et restait vert 10/10 sur onze vues recopiées — nom d'archive, nommage des entrées,
    périmètre, formats rendus —, dont celle de l'imager qui oubliait ses vidéos."""
    route = f.find(URLS, r'download_all|download-all')
    if not route:
        return False, None
    hand = f.find_code(VIEWS, rf'(?m)^def {_ROUTE_PREFIX}download_all(?:_media)?\s*\(')
    if hand:
        return 'partial', f"ZIP de file écrit dans l'app ({hand}) — `_pv['download_all']`"
    factory = f.find_code(VIEWS, r"_a?pv\[['\"]download_all['\"]\]")
    return (True, factory) if factory else (False, f"route {route} sans la vue de la fabrique")


def _queue_actions_common(f: _AppFiles):
    """▶ Démarrer tout, ⬇ Télécharger tout et 🗑 Tout effacer de la FILE câblés par les briques
    communes : chaque barre reçoit `start_url`, `clear_url` et — si elle montre le ⬇ —
    `download_url` (posées par `{% url … as … %}`) et `app` (les formats DÉCLARÉS du menu) ; le JS
    de l'app ne s'accroche plus aux boutons par leur id.

    Mesuré depuis le 2026-10-17. Les critères `start_all` / `clear_all` / `download_all` ne lisent
    que la ROUTE : ils étaient verts 10/10 pendant que les dix apps gardaient chacune leurs
    handlers (12 barres, `ROUTE §11 #29` le relevait le 15/09 : « 0/12 passent
    `start_url`/`clear_url` », « Télécharger tout désactivé à vie sur plusieurs apps » — sans
    `download_url`, le partial rend un bouton désactivé auquel six apps accrochaient un clic qui
    ne partait jamais). Un handler gardé À CÔTÉ des URLs ferait partir le POST deux fois, une
    bascule locale du ⬇ contredirait la barre globale : le critère est alors partiel.
    """
    bars, pieces = [], []
    for path in f.glob(TEMPLATES[0]):
        code = _sans_commentaires(f._read(path), '.html')
        rel = path.relative_to(f.root).as_posix() if path.is_relative_to(f.root) else path.as_posix()
        for m in _QUEUE_BAR_INCLUDE.finditer(code):
            bars.append((f"{f.app}/{rel}:{code.count(chr(10), 0, m.start()) + 1}",
                         code, dict(_INCLUDE_ARG.findall(m.group('args')))))
        for m in _QUEUE_PIECE_INCLUDE.finditer(code):
            pieces.append((f"{f.app}/{rel}:{code.count(chr(10), 0, m.start()) + 1}",
                           dict(_INCLUDE_ARG.findall(m.group('args')))))
    if not bars and not pieces:
        return None, None                  # aucune barre de file : rien à câbler
    # La FILE commune câble ses trois boutons elle-même ; reste qu'aucun JS d'app ne les lise.
    for proof, args in pieces:
        queue_id = args.get('queue_id', '').strip('\'"')
        for suffix in _QUEUE_PIECE_IDS:
            local = queue_id and _app_js_reads_id(f, queue_id + suffix)
            if local:
                return 'partial', (f"{proof} : `#{queue_id}{suffix}` encore lu par le JS de l'app "
                                   f"({local}) — geste ou bascule écrit à côté de la brique")
    if not bars:
        return True, pieces[0][0]
    for proof, code, args in bars:
        shows_download = args.get('show_download', '') not in ('', 'False')
        for key in ('start_url', 'clear_url') + (('download_url',) if shows_download else ()):
            value = args.get(key, '')
            if not value:
                return False, f"{proof} sans `{key}` — le bouton est câblé par l'app"
            if value[0] not in '\'"' and not re.search(rf"\{{%\s*url\s[^%]*\bas\s+{re.escape(value)}\s*%\}}", code):
                return False, f"{proof} : `{key}={value}` jamais posée par `{{% url … as {value} %}}` (attribut vide)"
        if shows_download and not args.get('app'):
            return False, f"{proof} sans `app` — le menu ⬇ ne lit pas les formats déclarés"
    for proof, _code, args in bars:
        for key in ('start_id', 'clear_id', 'download_id'):
            ident = args.get(key, '').strip('\'"')
            local = ident and _app_js_reads_id(f, ident)
            if local:
                return 'partial', (f"{proof} : `#{ident}` encore lu par le JS de l'app ({local}) — "
                                   f"geste ou bascule écrit à côté de la brique")
    return True, bars[0][0]


def _has_engine_select(f: _AppFiles) -> bool:
    """Y a-t-il un SÉLECTEUR de moteur dans l'UI ? — précondition commune des critères
    model_help / input_match_ui / model_caps_ui (gate « composant sans hôte → N/A »,
    verdict Fabien 14/08 étendu le 17/08 aux deux autres critères, même verdict).

    Signal 1 = SCHÉMA réel (PARAMS_JSON importé). Signal 2 (schéma muet — imager/enhancer
    ont des schémas ÉCLATÉS sans PARAMS_JSON) = un VRAI hôte dans le HTML : token de select
    moteur en position d'ATTRIBUT (id/name/for). Un commentaire qui ne fait que CITER un nom
    ne compte pas (faux positif avatarizer 17/08 : « params.py ne déclare plus …tts_model… »).
    Indéterminé (import raté) → True : ne jamais passer N/A à l'aveugle.

    ⚠ Les schémas ÉCLATÉS se lisent TOUS (`IMAGE_PARAMS_JSON`, `VIDEO_PARAMS_JSON`… — tout attribut
    `*PARAMS_JSON`), depuis le 2026-09-28 : l'imager n'était reconnu que par le select de sa card
    d'entrée (signal 2). Le jour où ce select est parti au volet (CARD_DESIGN §11.11 Étape 3 (c)),
    ses trois critères seraient passés N/A — et son `model_caps_ui` ROUGE aurait disparu de la
    grille sans que rien ne soit réparé. Le schéma, lui, déclarait toujours son select de modèle.
    Lecture par le DOMICILE `param_schema.declared_param_schemas` (tous les schémas déclarés) —
    le 28/09 elle la recopiait ici (`check_redundancy`, trouvaille corrigée le 29/09)."""
    try:
        from wama.common.utils.param_schema import declared_param_schemas
        declared = declared_param_schemas(f.app) or {}
        schema = [p for params in (declared.get('schemas') or {}).values()
                  for p in params if isinstance(p, dict)]
        engine_selects = [p['name'] for p in schema
                          if p.get('type') == 'select'
                          and (p.get('help_source')
                               or p['name'] in ('model', 'backend', 'engine',
                                                'model_to_use', 'tts_model'))]
    except Exception:
        return True
    if engine_selects:
        return True
    return bool(f.find(
        TEMPLATES,
        r'(?:id|name|for)\s*=\s*["\'][^"\']*'
        r'(?:model_to_use|modelSelect|ModelSelect|backendSelect|tts_model|'
        r'AiModel|audioEngine)'))


_MODELHELP_TYPES: tuple[str, ...] | None = None


def _modelhelp_capable_types() -> tuple[str, ...]:
    """Types de champ que `WamaParams._bindModelHelp` auto-câble — **LUS dans le JS**, jamais
    recopiés ici : le jour où la brique gagne un type, le critère suit tout seul. Repli sur
    `('select',)` si la lecture échoue — mieux vaut le type historique qu'un ensemble vide,
    qui ferait rougir en silence toutes les apps câblées de façon centralisée."""
    global _MODELHELP_TYPES
    if _MODELHELP_TYPES is None:
        try:
            js = (WAMA_ROOT / 'common/static/common/js/wama-params.js').read_text(
                encoding='utf-8', errors='replace')
            found = tuple(re.findall(
                r"registerRenderer\(\s*'([^']+)'[\s\S]{0,400}?modelHelp:\s*true", js))
        except OSError:
            found = ()
        _MODELHELP_TYPES = found or ('select',)
    return _MODELHELP_TYPES


def _model_help(f: _AppFiles):
    """Descriptif moteur — N/A quand l'UI n'offre AUCUN sélecteur de moteur (gate commun
    `_has_engine_select`, cas nommé 14/08 : le describer choisit son modèle vision
    AUTOMATIQUEMENT — exiger la brique revenait à exiger un composant sans hôte).

    DEUX câblages valent adoption (durci le 2026-08-28) :
      1. **explicite** — l'app cite `WamaModelHelp` / `wama-model-help` dans ses gabarits ou son JS ;
      2. **centralisé** — son schéma déclare `help_source`/`help_fallback` sur un type que
         `WamaParams._bindModelHelp` auto-câble, ET l'app rend ce schéma via `WamaParams`.

    Le (2) manquait : le critère ne grep que `wama/<app>/**`, il déclarait donc ROUGE une app
    dont la brique est **vivante**. Même leçon que `_queue_entry` — *un critère qui mesure du
    MARKUP doit SUIVRE ce markup quand il se centralise*, et un gate cherche un APPEL, pas une
    MENTION. Portée MESURÉE avant durcissement (28/08, les 10 apps) : **une seule bascule**
    (avatarizer) ; 8 étaient déjà vertes en explicite, describer reste N/A."""
    ev = f.find(TEMPLATES + JS, r'wama-model-help|WamaModelHelp')
    if ev:
        return True, ev
    rend = f.find(TEMPLATES + JS, r'WamaParams\s*\.\s*(?:render|settingsModal)\s*\(')
    if rend:
        # TOUS les schémas déclarés (`declared_param_schemas`, le domicile que lit déjà
        # `_has_engine_select`) — 2026-10-11 : ne lire que `PARAMS_JSON` rendait ROUGE l'enhancer,
        # dont les deux schémas (`MEDIA_PARAMS_JSON`, `AUDIO_PARAMS_JSON`) câblent l'aide sur ses
        # volets générés, mesurée vivante au navigateur.
        try:
            from wama.common.utils.param_schema import declared_param_schemas
            declared = declared_param_schemas(f.app) or {}
            schema = [p for params in (declared.get('schemas') or {}).values()
                      for p in params if isinstance(p, dict)]
        except Exception:
            schema = []
        types = _modelhelp_capable_types()
        champs = [p['name'] for p in schema
                  if p.get('type') in types and (p.get('help_source') or p.get('help_fallback'))]
        if champs:
            return True, f"{rend} (auto-câblé par WamaParams sur {', '.join(champs)})"
    if not _has_engine_select(f):
        return None, None
    return False, None


def _model_caps_ui(f: _AppFiles):
    """L'écran DÉRIVE des capacités du modèle choisi — deux formes valent adoption :

    • DÉCLARATIVE (la cible, philosophie point 3) : un réglage du schéma déclare `cap_from` —
      borné, imposé ou rappelé par une capacité du catalogue ; `WamaParams` le câble seul, dans
      le volet, la modale d'élément et la modale de lot ;
    • câblée : la brique `WamaModelCaps` appelée par le gabarit ou le JS de l'app (options
      filtrées, contrôle grisé, section montrée).

    Jusqu'au 2026-10-02 seule la seconde était reconnue : l'imager, qui borne durée, cadence,
    pas et guidage par `cap_from` depuis le 23/09, était ROUGE — le critère avait un mécanisme
    de retard. N/A sans moteur IA (verdict du 13/08) ni sélecteur de moteur (verdict du 17/08,
    gate commun `_has_engine_select`)."""
    if not (_uses_models(f) and _has_engine_select(f)):
        return None, None
    # Deux graphies d'UNE déclaration : l'argument d'un `Param(…, cap_from={…})` (params.py écrit
    # à la main) et la clé du schéma rendu au littéral (`'cap_from': {…}`, params.py GÉNÉRÉ d'une
    # jumelle, `params_gen`) — la seconde n'était pas lue (2026-11-06).
    declared = f.find_code(PARAMS, r"""\bcap_from\s*=\s*\{|['"]cap_from['"]\s*:\s*\{""")
    if declared:
        # Réglage par réglage (2026-11-05) : un `cap_from` ailleurs ne couvre pas un réglage qu'une
        # capacité NOMME sans qu'il y soit lié — le composer était VERT par sa durée, quand
        # « Voix », nommée par `supports_vocals`, restait active sous un modèle qui ne chante pas.
        unbound = _capability_named_unbound(f)
        if unbound:
            return False, f"réglages nommés par une capacité sans liaison : {', '.join(sorted(unbound))}"
        return True, f"{declared} — réglage borné par une capacité du modèle (`cap_from`)"
    # Un APPEL de la brique, hors commentaire (2026-10-13). Le motif était le NOM seul, cherché
    # dans le texte brut : le transcriber et l'enhancer étaient VERTS par le commentaire qui
    # annonçait le RETRAIT de leur `WamaModelCaps` (`{% comment %}… est RETIRÉ…`). Un câblage JS
    # relie ses réglages hors du schéma : la lecture réglage par réglage ne le voit pas.
    wired = _present(f, TEMPLATES + JS, r'\bWamaModelCaps\s*\.\s*init\s*\(', code=True)
    if wired[0]:
        return wired
    named = _capability_named_settings(f)
    if named == set():
        return None, ("aucune capacité des modèles proposés par ses selects ne nomme un de ses "
                      "réglages (`params`, `supports_<réglage>`)")
    return False, (f"réglages nommés par une capacité : {', '.join(sorted(named))}"
                   if named else None)


def _capability_named_unbound(f: _AppFiles) -> set:
    """Les réglages qu'une capacité NOMME (`_capability_named_settings`) sans qu'aucune liaison
    `cap_from` ne les relie au modèle choisi — `set()` quand tout est relié ou le catalogue illisible."""
    named = _capability_named_settings(f)
    if not named:
        return set()
    try:
        from wama.common.utils.param_schema import cap_bindings, declared_param_schemas
        declared = declared_param_schemas(f.app) or {}
        bound = {p.get('name') for params in (declared.get('schemas') or {}).values()
                 for p in params if isinstance(p, dict) and cap_bindings(p)}
    except Exception:
        return set()
    return set(named) - bound


def _capability_named_settings(f: _AppFiles):
    """Les réglages de l'app qu'une capacité d'un modèle PROPOSÉ par ses selects NOMME — ou None
    si le catalogue est illisible (jamais un N/A à l'aveugle).

    « Nommer » est ce que le vocabulaire canonique dit déjà : `params`, « noms de paramètres UI
    pertinents pour ce moteur » (reader, enhancer), et les drapeaux `supports_<x>` du moteur
    (`BaseModelBackend`) quand l'app a un réglage `<x>` (transcriber : `hotwords`). Les modèles
    sont ceux que l'endpoint des selects sert — `get_registry_models` sur `options_query`, la
    lecture de `app_registry._select_models_capabilities` —, de TOUS les selects du catalogue.

    Ce que la règle ne voit pas, et pourquoi c'est sans perte : une capacité NUMÉRIQUE qui borne
    un réglage d'un autre nom (`max_duration_s` → `duration`) n'est reliée que par `cap_from`,
    reconnu avant cette lecture. Née pour le describer (2026-10-13) : trois selects (transcription,
    vision, langage) dont aucun modèle ne déclare un réglage du describer — rien à dériver."""
    try:
        from wama.common.utils.param_schema import declared_param_schemas
        from wama.model_manager.services import get_registry_models
        declared = declared_param_schemas(f.app) or {}
        schema = [p for params in (declared.get('schemas') or {}).values()
                  for p in params if isinstance(p, dict)]
        names = {p.get('name') for p in schema}
        named = set()
        for p in schema:
            if p.get('options_source') != 'catalog' or not p.get('options_query'):
                continue
            query = dict(p['options_query'])
            _choices, info = get_registry_models(query.pop('source', None), **query)
            for d in info:
                caps = d.get('capabilities') or {}
                named |= names & set(caps.get('params') or [])
                named |= {k[len('supports_'):] for k in caps
                          if k.startswith('supports_') and k[len('supports_'):] in names}
        return named
    except Exception:
        return None


def _modes_declared(f: _AppFiles):
    """Modes déclarés — ou ABSENCE DÉCLARÉE (`{'domains': []}` = « j'ai considéré, le
    comportement ne diverge pas ») → non applicable. Un mode n'existe que si le comportement
    diverge (doctrine common/README §Modes) ; exiger un mode factice d'une app mono-geste
    (composer/reader/describer, 14/08) sanctionnait la doctrine — même logique que
    PROMPT_TARGETS vide (gate F6, 14/08). Clé ABSENTE = toujours rouge (non traité)."""
    try:
        # L'ACCESSEUR, pas le dict brut : `get_app_modes` porte le repli JUMELLE depuis le
        # 2026-09-04 (« une jumelle perdait SILENCIEUSEMENT les inputs[] de sa source »).
        # Lire `APP_MODES` directement court-circuitait le seul point qui les connaît.
        from wama.common.utils.app_modes import get_app_modes
        entry = get_app_modes(f.app) or None
    except Exception:
        entry = None
    if entry is None:
        return False, "absente d'APP_MODES (ni modes, ni absence déclarée)"
    if not entry.get('domains'):
        return None, None
    return True, f"common/utils/app_modes.py APP_MODES['{f.app}']"


def _duplicate_wiring(f: _AppFiles):
    # RÉALIGNÉ le 2026-08-23 sur son jumeau `_delete_wiring` (pending 6 du §REPRISE 22→23) :
    # écrit AVANT lui, il portait encore les deux faiblesses corrigées sur le jumeau le
    # 2026-08-22 — sans avoir produit de faux verdict, mais la faiblesse était la même :
    #   • `find` et non `find_code` — un COMMENTAIRE citant `.duplicate-btn` (queue-actions.js
    #     en est plein) suffisait à fabriquer un faux DOUBLE-FIRE ;
    #   • l'attribut mesuré SANS la classe — un `data-duplicate-url` posé sur un bouton d'une
    #     autre graphie aurait validé un câblage que la délégation n'atteint jamais
    #     (le faux vert constaté sur enhancer pour la suppression, même mécanique).
    data_url = f.find_code(TEMPLATES, r'class="[^"]*(?<![\w-])duplicate-btn[^"]*"[^>]*data-duplicate-url'
                                      r'|data-duplicate-url[^>]*class="[^"]*(?<![\w-])duplicate-btn')
    # (?<![\w-]) : ne pas compter `.batch-duplicate-btn` (bouton de la card MÈRE,
    # hors périmètre — la brique queue-actions ne cible que `.duplicate-btn`).
    local = f.find_code(JS, r"(?<![\w-])\.duplicate-btn|(?<![\w-])duplicate-btn'\)|(?<![\w-])duplicate-btn\"\)")
    if data_url and not local:
        return True, data_url
    if data_url and local:
        return False, f"DOUBLE-FIRE possible: brique + handler local {local}"
    if local:
        return 'partial', f"{local} (impl locale, brique queue-actions non consommée)"
    return False, None


def _delete_wiring(f: _AppFiles):
    """Suppression d'un ÉLÉMENT câblée sur la brique `queue-actions.js` — jumeau de
    `_duplicate_wiring`, écrit le 2026-08-22 le jour où la brique a existé.

    ⚠ POURQUOI IL N'EXISTAIT PAS AVANT, et ce que ça dit de la grille (question de Fabien).
    La duplication avait son critère depuis longtemps ; la suppression n'en avait aucun, non
    par oubli mais parce qu'il n'y avait **pas de brique** : le registre des mécanismes recense
    ce qui EXISTE, donc `mechanisms_without_criterion()` ne pouvait rien signaler d'absent. Le point
    aveugle de la grille n'est pas « un mécanisme sans critère » — celui-là est détecté — c'est
    **« un geste sans brique »** : 10 apps faisant la même chose de 6 façons, sans domicile
    commun, et aucun instrument n'avait de nom pour ça. C'est le scénario fonctionnel
    `<app>.duplicate_delete` qui l'a trouvé, en butant sur le nommage réel.

    Les 6 graphies relevées ce jour-là : `delete-btn` (6 apps), `job-delete-btn` (converter ×2),
    `btn-delete-job` (avatarizer), `js-audio-delete`/`js-delete-enhancement` (enhancer),
    `video-delete-btn` (imager vidéo), `data-action="delete"` sans classe (reader).
    """
    # Le contrat de la brique est un COUPLE : la classe `.delete-btn` ET l'attribut
    # `data-delete-url`. Mesurer le seul attribut produit un FAUX VERT — constaté sur enhancer
    # dans la minute qui a suivi l'écriture de ce critère : il porte `data-delete-url` sur un
    # bouton `js-delete-enhancement`, donc la délégation ne se déclenche JAMAIS et le critère
    # validait un câblage inexistant.
    data_url = f.find_code(TEMPLATES, r'class="[^"]*(?<![\w-])delete-btn[^"]*"[^>]*data-delete-url'
                                      r'|data-delete-url[^>]*class="[^"]*(?<![\w-])delete-btn')
    # (?<![\w-]) : ne compter NI `.batch-delete-btn` (card mère, hors périmètre), NI les
    # graphies préfixées (`job-delete-btn`…) — celles-ci sont justement ce qu'on veut voir
    # rester en `partial` tant que l'app n'est pas portée.
    # `find_code` et NON `find` : le converter portait un COMMENTAIRE disant « la brique délègue
    # sur `.delete-btn` », et un `find` brut y lisait un handler local — donc un faux DOUBLE-FIRE
    # sur l'app justement portée. Exactement la leçon d'`inspector_adapters` (19/08), refaite le
    # jour même : un critère qu'un commentaire fait mentir devine au lieu de mesurer.
    local = f.find_code(JS, r"(?<![\w-])\.delete-btn|(?<![\w-])delete-btn'\)|(?<![\w-])delete-btn\"\)")
    if data_url and not local:
        return True, data_url
    if data_url and local:
        # Exactement le défaut que §3 de CARD_DESIGN décrit : l'app ET la brique répondent au
        # même clic, donc DEUX requêtes de suppression. Le portage doit être ATOMIQUE.
        return False, f"DOUBLE-FIRE possible: brique + handler local {local}"
    if local:
        return 'partial', f"{local} (impl locale, brique queue-actions non consommée)"
    return False, None


def _settings_wiring(f: _AppFiles):
    """⚙ Paramètres câblé sur la brique `queue-actions.js` — troisième jumeau, écrit le
    2026-08-23 le jour où la brique a existé (cf. `_delete_wiring`, même histoire à un mois).

    ⚠ CE QUE CE CRITÈRE MESURE DE PLUS QUE SES DEUX JUMEAUX. Dupliquer et supprimer SONT des
    POST : le contrat tient dans le gabarit (`classe + data-*-url`), et la brique fait le reste.
    ⚙ ne fait qu'OUVRIR une modale propre à l'app : le contrat est donc en DEUX morceaux, et un
    seul des deux ne prouve rien —
      • le gabarit rend `.settings-btn[data-id]` (sinon la délégation ne voit rien) ;
      • le JS déclare `WamaQueueActions.onSettings(...)` (sinon le clic est délégué… à personne,
        et la brique le dit en console, mais l'écran, lui, reste mort).
    C'est exactement l'écart « ADOPTION vs FONCTIONNEMENT » de WAMA_VERIFICATION §1, réduit ici
    autant qu'une analyse statique le permet : le reste se prouve au clic (`<app>.settings`).

    ⚠ ET LE PIÈGE PROPRE À CE CRITÈRE : `.settings-btn` est LU par plusieurs apps pour reporter
    des `data-*` sur le gear (converter `index.html`, avatarizer, transcriber). Une LECTURE n'est
    pas un handler, et la compter comme telle produirait un faux DOUBLE-FIRE sur des apps
    correctement portées. On ne cherche donc pas la mention de la classe, on cherche les deux
    idiomes qui ACCROCHENT un clic — `closest('.settings-btn')` (délégation) et
    `querySelectorAll('.settings-btn')` (bind par bouton) — en laissant passer le
    `querySelector` singulier, qui est le geste de lecture. Lire un MÉCANISME, pas un motif :
    c'est la leçon des 5 erreurs de diagnostic du 2026-08-22.
    """
    markup = f.find_code(TEMPLATES, r'class="[^"]*(?<![\w-])settings-btn[^"]*"[^>]*data-id'
                                    r'|data-id[^>]*class="[^"]*(?<![\w-])settings-btn')
    declare = f.find_code(JS + TEMPLATES, r'WamaQueueActions\.onSettings')
    # (?<![\w-]) : ne compter ni `.batch-settings-btn` (lot, hors périmètre) ni `.save-settings-btn`
    # (pied de modale) — deux classes qui contiennent `settings-btn` en sous-chaîne.
    local = f.find_code(JS, r"closest\(\s*['\"][^'\"]*(?<![\w-])\.settings-btn"
                            r"|querySelectorAll\(\s*['\"][^'\"]*(?<![\w-])\.settings-btn")
    if local:
        return False, f"DOUBLE-FIRE possible: brique + handler local {local}"
    if markup and declare:
        return True, f"{markup} + {declare}"
    if markup:
        return 'partial', f"{markup} (bouton au contrat, mais AUCUN ouvreur déclaré — clic inerte)"
    if declare:
        return 'partial', f"{declare} (ouvreur déclaré, mais le gabarit ne rend pas .settings-btn[data-id])"
    return False, None


def _delete_batch_state(f: _AppFiles):
    """La suppression d'un élément dit ce que DEVIENT son lot, par la brique (2026-09-15).

    ⚠ LE TROU QUE `_delete_wiring` LAISSAIT. Il atteste le BOUTON et la délégation, jamais la
    RÉPONSE de la vue. Le 2026-08-23 la brique `queue-actions.js` a rendu son rechargement
    conditionnel à un champ `batch_changed` que chaque vue écrivait à la main ; converter et
    imager ne l'écrivaient pas, et un lot réduit à une card restait affiché en lot — pendant que
    `delete_wiring` était vert 10/10 (constat Fabien le 14/09 ; `ROUTE §10.2`, bloc du 15/09).
    *Un critère sur le déclencheur ne dit rien de ce que le geste produit.*

    Mesure : la vue RELÈVE le lot par la brique avant la suppression (`batch_snapshot`) ET le
    RÉPOND (`batch_state`) — c'est ce que `queue-actions.js` lit pour mettre la file à jour sans
    rechargement de la page. Les deux formes écrites à la main retirées le 15/09
    (`batch_changed`, `find_member_batch` — REMOVAL_LEDGER R62/R63) sont une RÉGRESSION.
    """
    if not f.find_code(URLS, r"name=['\"]delete['\"]"):
        return None, None
    main = f.find_code(VIEWS, r'batch_changed|find_member_batch')
    releve = f.find_code(VIEWS, r'\bbatch_snapshot\(')
    etat = f.find_code(VIEWS, r'\bbatch_state\(')
    if main:
        return False, (f"lot de l'élément écrit À LA MAIN ({main}) — brique "
                       "`batch_common.batch_snapshot` / `batch_state`")
    if releve and etat:
        return True, f"{releve} + {etat}"
    factory = _factory_gesture(f, 'delete')     # le 🗑 de la fabrique relève et répond le lot
    if factory:
        return True, f"{factory} (`make_item_views` : `batch_snapshot` + `batch_state`)"
    if releve or etat:
        return 'partial', (f"{releve or etat} (il faut les DEUX : relever le lot avant la "
                           "suppression, et le répondre)")
    return False, None


def _release_card_file(f: _AppFiles):
    """Retirer une card LIBÈRE ses fichiers par la brique (`release_card_file`, 2026-10-01).

    ⚠ CE CRITÈRE S'APPELAIT `safe_delete` et cherchait `safe_delete_file` dans les vues. Juste
    tant que retirer une card EFFAÇAIT ; faux depuis la décision D34 de `MEDIA_STORAGE_TIERING`
    (`78479ed9`) : la brique a deux verbes sous une même règle (propriété + partage) —
    `release_card_file` pour une card qu'on RETIRE, `safe_delete_file` pour une card qui REMPLACE
    son résultat (relance). Mesuré le jour du recalage : les cinq apps qui n'ont aucune relance
    dans leurs vues étaient ROUGES pour avoir suivi la règle, deux étaient vertes par un
    COMMENTAIRE citant l'ancien nom (`find` brut), trois par leur relance — aucun des dix
    verdicts ne parlait du retrait d'une card. *Un critère doit suivre la règle qu'il mesure.*

    Mesure une ADOPTION dans les vues, commentaires neutralisés. VERT : le verbe à l'échelle de
    la card (`release_card_files` — ses champs fichier ET ses listes de chemins déclarées, lus de
    ses déclarations ; D35, les dix apps le 2026-10-02). PARTIEL : le seul verbe champ par champ
    (`release_card_file`) — juste, mais d'après une liste de champs écrite dans la vue, qui peut
    diverger du modèle (c'est l'état d'une jumelle pas encore régénérée). Le FONCTIONNEMENT —
    les trois gestes de retrait, sur chaque app — est tenu par `tests_queue_delete_contract`
    (champs fichier) et `tests_card_listed_files` (listes).
    """
    release = f.find_code(VIEWS, r'\brelease_card_files\(') or _factory_gesture(f, 'delete')
    if release:
        return True, release
    per_field = f.find_code(VIEWS, r'\brelease_card_file\(')
    if per_field:
        return 'partial', (f"{per_field} : libération champ par champ, d'après une liste écrite "
                           "dans la vue — `release_card_files(card)` lit ce que la card porte")
    replace_only = f.find_code(VIEWS, r'\bsafe_delete_file\(')
    if replace_only:
        return False, (f"{replace_only} : `safe_delete_file` seul — il EFFACE, il est réservé à la "
                       "relance ; retirer une card passe par `release_card_files`")
    return False, "aucun `release_card_files()` dans les vues — les fichiers d'une card retirée ne sont ni libérés ni annoncés"


def _card_in_batch(f: _AppFiles):
    """La card rendue SEULE (`card_html`) connaît sa position dans la file (2026-09-15).

    `in_batch` décide de la forme d'une card de fille de lot (marge, titres, lecteur masqué).
    Au rendu de la file, `common/_queue_entry.html` le pose d'après `is_unitary` ; mais la vue
    `card_html` — celle qui redemande une card sans rechargement de la page — le recalculait
    à la main. Mesuré le 2026-09-15 sur les 11 vues : cinq variantes, dont une FAUSSE
    (`.exists()` de l'enhancer : un lot unitaire rendait une card de fille) et quatre ABSENTES
    (la fille rafraîchie perdait son apparence de fille). La brique est `is_batch_child`.
    """
    if not f.find_code(URLS, r'card_html'):
        return None, None
    # La fabrique de la card rendue seule (`item_views.make_card_view`, 2026-11-02) pose
    # `in_batch` par `is_batch_child` : une vue qui la prend n'a plus l'appel sous les yeux.
    brique = f.find_code(VIEWS, r'\bis_batch_child\(') or f.find_code(VIEWS, r'\bmake_card_view\(')
    main = f.find_code(VIEWS, r'batch__total__gt|\bin_batch\s*=\s*(?!is_batch_child\b)[\w(]')
    if brique and not main:
        return True, brique
    if brique:
        return 'partial', f"{brique} + calcul À LA MAIN restant ({main})"
    if main:
        return False, f"`in_batch` calculé À LA MAIN ({main}) — brique `batch_common.is_batch_child`"
    return False, ("`card_html` sans `in_batch` — une fille de lot redemandée au serveur perd son "
                   "apparence de fille")


def _card_refresh_common(f: _AppFiles):
    """Une card se redemande au serveur par la brique `WamaApp.fetchCard` (2026-09-15).

    Le rendu d'une card est serveur (`card_html`, CARD_DESIGN §3) ; le REDEMANDER était recopié
    dans chaque app, sous CINQ noms mesurés ce jour (`refreshCard` ×7, `upsertCard`,
    `insertRenderedCard`, `fetchCardHtml`, `refreshAudioCard`) et une copie en ligne dans la
    boucle de polling du synthesizer — et avec deux formes de réponse (HTML, JSON pour l'imager).
    Un critère sur un NOM de fonction en aurait manqué la moitié : le signal commun est la
    référence du JS à la route de card (`cardHtml`, `card_html`…), casse ignorée, hors
    commentaires. Une app qui passe cette URL à la brique (`WamaApp.fetchCard(APP.urls.cardHtml,
    id)`) est portée ; un `fetch(` direct sur elle reste une copie.
    """
    brique = f.find_code(JS + TEMPLATES, r'WamaApp\.fetchCard\(')
    fetch_local = f.find_code(JS, r'(?i)fetch\([^;\n]*card_?html')
    mention = f.find_code(JS, r'(?i)card_?html')
    if brique and fetch_local:
        return 'partial', f"{brique} + copie locale restante ({fetch_local})"
    if brique:
        return True, brique
    if mention:
        return False, (f"copie locale du rafraîchissement de card ({mention}) — à porter sur "
                       "`WamaApp.fetchCard`")
    return None, None


def _batch_read_common(f: _AppFiles):
    """Les ÉLÉMENTS d'un lot se lisent par la brique `batch_common.batch_elements` (2026-09-22).

    La brique existait depuis le 08/09 (`elements_du_lot`, écrite pour le partage) sans garantir
    l'ordre des lignes ; elle le garantit désormais, charge l'élément en une requête et sert les
    DEUX formes de rattachement. Mesuré le jour même : **0 app sur 10** l'appelle depuis ses
    vues — chacune réécrit `batch.items.select_related('<fk>').order_by('row_index')` (ou
    `.all()`, ou sans ordre) dans ses vues de lot : 60 sites sous cinq graphies, dont des
    lectures NON ordonnées là où l'ordre compte (téléchargement de lot, duplication). Les vues
    GÉNÉRÉES du bac à sable passent par la brique ; ce critère rend visible le portage
    restant des apps réelles, exactement comme `card_refresh_common` l'a fait pour le JS.
    Un `.items.` manipulé pour ÉCRIRE (reorder, purge) n'est pas une lecture d'éléments :
    seuls les itérateurs de lecture comptent.
    """
    brique = f.find_code(VIEWS, r'\bbatch_elements\(')
    local = f.find_code(VIEWS, r'\.items\.(select_related|all|filter|exclude|order_by)\(')
    if brique and local:
        return 'partial', f"{brique} + lecture locale restante ({local})"
    if brique:
        return True, brique
    if local:
        return False, (f"éléments du lot lus à la main ({local}) — à porter sur "
                       "`batch_common.batch_elements` (ordre des lignes garanti)")
    return None, "aucune lecture de lot dans les vues"


def _batch_views_common(f: _AppFiles):
    """Les six vues de lot viennent de la fabrique commune `batch_views.make_batch_views` (2026-09-22).

    VRAI : la fabrique est appelée et plus aucune vue de lot n'est définie à la main ;
    PARTIEL : fabrique appelée, mais une vue de lot reste locale — soit un reste de portage, soit
    un écart ASSUMÉ et déclaré (describer : `batch_download` multi-format `?fmt=`, hors de la
    convention `output_file`) ; FAUX : tout à la main ; N/A : aucune vue de lot.
    `start_batch` (imager) et `batch_update_settings` (synthesizer) sont des graphies déviantes
    de `batch_start` / `batch_update`.
    """
    # `batch_update_settings` : la graphie sous laquelle le synthesizer gardait SA vue de réglages
    # de lot — le motif ne la voyait pas, l'app était verte avec une vue locale (2026-10-02).
    local_re = (r'(?m)^def (batch_(start|delete|duplicate|update(_settings)?|download|status'
                r'|promote|realign)|start_batch)\(')
    brique = f.find_code(VIEWS, r'\bmake_batch_views\(')
    local = f.find_code(VIEWS, local_re)
    if brique and local:
        return 'partial', f"{brique} + vue de lot encore locale ({local})"
    if brique:
        return True, brique
    if local:
        return False, (f"vues de lot écrites à la main ({local}) — fabrique "
                       "`batch_views.make_batch_views`")
    return None, 'aucune vue de lot'


def _app_scripts_common(f: _AppFiles):
    """Le gabarit d'app charge le socle JS commun (`_app_scripts.html`, ROUTE §11 #25).

    VRAI : socle inclus et aucune de ses briques reposée à la main ; PARTIEL : socle inclus,
    une brique encore en balise propre ; FAUX : balises recopiées sans socle ; N/A : aucune.
    """
    core = r"common/js/(wama-params|wama-eta|batch-import|wama-import|wama-global-progress)\.js"
    socle = f.find_code(TEMPLATES, r"_app_scripts\.html")
    local = f.find_code(TEMPLATES, core)
    if socle and local:
        return 'partial', f"{socle} + brique du socle encore en balise ({local})"
    if socle:
        return True, socle
    if local:
        return False, f"balises du socle recopiées ({local}) — inclure `common/_app_scripts.html`"
    return None, 'aucun script de page d’app'


def _progress_views_common(f: _AppFiles):
    """Les vues de PROGRESSION (`progress` d'une card, `global_progress` de la file) viennent de
    la fabrique commune `progress_views.make_progress_views` (2026-10-03, `ROUTE §11 #37`).

    Mesuré ce jour-là : dix `global_progress` à trois formules et quatre vocabulaires de clés,
    huit `progress` au même squelette recopié. VRAI : fabrique appelée et plus aucune vue de
    progression écrite à la main ; PARTIEL : fabrique appelée, une vue reste locale ; FAUX : tout
    à la main ; N/A : aucune vue de progression. `status` (converter) et `get_process_progress`
    (ancien anonymizer) sont des graphies de la vue d'une card.
    """
    local_re = (rf'(?m)^def ({_ROUTE_PREFIX}(global_)?progress|status|get_process_progress'
                r'|process_progress)\(')
    brique = f.find_code(VIEWS, r'\bmake_progress_views\(')
    local = f.find_code(VIEWS, local_re)
    if brique and local:
        return 'partial', f"{brique} + vue de progression encore locale ({local})"
    if brique:
        return True, brique
    if local:
        return False, (f"vues de progression écrites à la main ({local}) — fabrique "
                       "`progress_views.make_progress_views`")
    return None, 'aucune vue de progression'


def _process_start_common(f: _AppFiles):
    """Le ▶ d'UN process (`start/<pk>/<process>/`, `ROUTE §10.6` 5.1) vient de la fabrique commune
    `process_views.make_process_start_view` (2026-10-04 : la vue était recopiée dans six apps).

    VRAI : fabrique appelée, aucune vue de ce geste écrite à la main ; PARTIEL : les deux ;
    FAUX : l'app déclare un pipeline (`register_app_pipeline`) et écrit la vue à la main, ou n'a
    pas de ▶ par process ; N/A : l'app ne déclare pas de pipeline."""
    declared = f.find_code(PY, r'\bregister_app_pipeline\(')
    brique = f.find_code(VIEWS, r'\bmake_process_start_view\(')
    local = f.find_code(VIEWS, r'(?m)^def \w*start\w*\([^)]*\bprocess\b')
    if brique and local:
        return 'partial', f"{brique} + ▶ de process encore local ({local})"
    if brique:
        return True, brique
    if local:
        return False, (f"▶ de process écrit à la main ({local}) — fabrique "
                       "`process_views.make_process_start_view`")
    if declared:
        return False, f"pipeline déclaré ({declared}) sans ▶ par process"
    return None, 'aucun pipeline déclaré'


def _item_views_common(f: _AppFiles):
    """Le ▶ d'une card, le ▶ et le 🗑 de la file viennent de la fabrique commune
    `item_views.make_item_views` (2026-10-29, ROUTE §11 #39 : trente copies dans dix apps).

    VRAI : fabrique appelée, aucune de ces vues écrite à la main ; PARTIEL : fabrique appelée, une
    vue encore locale (anonymizer : « tout lancer » par sa chaîne de lot, en attente de décision) ;
    FAUX : tout à la main ; N/A : aucune de ces vues. Les graphies déviantes comptent
    (`start_generation`, `start_all_generations`, `clear_all_media`, domaine `audio_`)."""
    local_re = (rf'(?m)^def ({_ROUTE_PREFIX}(start|start_all|clear_all)|start_generation'
                r'|restart_generation|start_all_generations|clear_all_media)\(')
    brique = f.find_code(VIEWS, r'\bmake_item_views\(')
    local = f.find_code(VIEWS, local_re)
    if brique and local:
        return 'partial', f"{brique} + vue encore locale ({local})"
    if brique:
        return True, brique
    if local:
        return False, (f"▶ / tout lancer / tout effacer écrits à la main ({local}) — fabrique "
                       "`item_views.make_item_views`")
    return None, 'aucune vue de lancement ni d’effacement de file'


#: Les gestes d'une card que `make_item_views` fabrique depuis le 2026-11-01 (ROUTE §11 #42 ④),
#: et les graphies sous lesquelles les apps les écrivent encore à la main.
ELEMENT_GESTURES = ('stop', 'delete', 'duplicate', 'download', 'update_settings')
_LOCAL_ELEMENT_GESTURE = (rf'(?m)^def ({_ROUTE_PREFIX}(stop|delete|duplicate|download|update_settings)'
                          rf'|{_ROUTE_PREFIX_REQUIRED}update|update_job|cancel'
                          r'|(delete|duplicate|force_reset)_generation)\(')


def _factory_gesture(f: _AppFiles, gesture: str):
    """La preuve que les vues prennent le geste `gesture` d'une card à la fabrique commune
    (`<vues>['<geste>']` d'un `make_item_views`), ou None."""
    if not f.find_code(VIEWS, r'\bmake_item_views\('):
        return None
    return f.find_code(VIEWS, rf"\[\s*'{gesture}'\s*\]")


def _duplicate_instance(f: _AppFiles):
    """⧉ par la brique `duplicate_instance` — appelée dans les vues, ou par la fabrique dont les
    vues prennent le ⧉ (`make_item_views`, 2026-11-01)."""
    found = f.find(VIEWS, r'duplicate_instance') or _factory_gesture(f, 'duplicate')
    return (True, found) if found else (False, None)


#: Une vue qui DÉLÈGUE au geste de la fabrique — `_iv['stop'](request, pk)`, ou la vue du module
#: qui le porte, `stop(request, pk)` — n'est pas une vue écrite à la main : c'est l'adresse d'une
#: spécificité déclarée (le converter : `cancel`, qui retire d'abord une conversion rapide).
_DELEGATES_TO_FACTORY = re.compile(r"\[\s*'(?:{g})'\s*\]\s*\(|(?<![\w.])(?:{g})\(\s*request\b"
                                   .format(g='|'.join(ELEMENT_GESTURES)))


def _hand_written_gesture(f: _AppFiles):
    """La preuve (`chemin:ligne`) d'un geste de card écrit à la main dans les vues, ou None — une
    définition de `_LOCAL_ELEMENT_GESTURE` dont le corps ne délègue pas à la fabrique."""
    head = re.compile(_LOCAL_ELEMENT_GESTURE)
    for path in [p for pattern in VIEWS for p in f.glob(pattern)]:
        text = _sans_commentaires(f._read(path), path.suffix)
        for m in head.finditer(text):
            end = re.compile(r'(?m)^\S').search(text, m.end())
            if _DELEGATES_TO_FACTORY.search(text[m.end():end.start() if end else len(text)]):
                continue
            try:
                rel = path.relative_to(WAMA_ROOT).as_posix()
            except ValueError:
                rel = path.as_posix()
            return f"{rel}:{text.count(chr(10), 0, m.start()) + 1}"
    return None


def _element_views_common(f: _AppFiles):
    """⏹ ⬇ 🗑 ⧉ ⚙ d'une card par la fabrique commune (`make_item_views`, 2026-11-01), qui les lit
    à la déclaration que l'app donne à sa fabrique de lot. VRAI : les cinq, aucun écrit à la main ;
    PARTIEL : certains ; FAUX : aucun. Mesuré le jour de sa naissance : l'enhancer seul, les neuf
    autres apps écrivant encore les leurs (≈ 45 vues) ; les dix le 2026-11-02."""
    taken = [g for g in ELEMENT_GESTURES if _factory_gesture(f, g)]
    local = _hand_written_gesture(f)
    if len(taken) == len(ELEMENT_GESTURES) and not local:
        return True, _factory_gesture(f, 'duplicate')
    if taken:
        return 'partial', (f"fabrique : {', '.join(taken)}"
                           + (f" ; encore à la main : {local}" if local else ''))
    if local:
        return False, f"gestes d'une card écrits à la main ({local}) — `make_item_views`"
    return None, "aucun geste d'une card"


def _settings_route(f: _AppFiles):
    """La route qui enregistre les réglages d'UN élément suit `WAMA_APP_CONVENTIONS §3.1` :
    `settings/<int:pk>/`, nommée `update_settings` (2026-09-24).

    Mesuré ce jour-là : un même geste sous quatre noms (`update`, `update_options`,
    `update_settings`, `save_settings`) et cinq chemins — le générateur avait besoin d'une table
    d'alias pour les reconnaître, et chaque jumelle héritait l'orthographe de sa source.
    VRAI : nom et chemin conventionnels ; PARTIEL : nom conventionnel, autre chemin (imager :
    `settings/<id>/` est la LECTURE) ; FAUX : autre nom, ou `update_settings` SANS identifiant
    (anonymizer : route globale) ; N/A : aucune route d'édition d'élément.
    Tenu aussi par `tests_endpoints.ItemEditRouteConventionTest`.
    """
    variants = ('update', 'update_job', 'update_options', 'update_settings', 'save_settings')
    rx = re.compile(r"path\(\s*['\"](?P<route>[^'\"]*)['\"].*?name=['\"](?P<name>\w+)['\"]")
    found = []
    for n, line in enumerate(f.text(URLS).splitlines(), 1):
        m = rx.search(line.split('#', 1)[0])
        if m and m.group('name') in variants:
            found.append((m.group('name'), m.group('route'), f'{f.app}/urls.py:{n}'))
    item = [r for r in found if '<int:' in r[1]]
    canonical = [r for r in item if r[0] == 'update_settings']
    if any(r[1] == 'settings/<int:pk>/' for r in canonical):
        return True, next(r[2] for r in canonical if r[1] == 'settings/<int:pk>/')
    if canonical:
        name, route, where = canonical[0]
        return 'partial', f"{where} : nom conventionnel, chemin `{route}` (attendu `settings/<int:pk>/`)"
    if item:
        name, route, where = item[0]
        return False, f"{where} : `{name}` (`{route}`) — attendu `update_settings` sur `settings/<int:pk>/`"
    if found:
        name, route, where = found[0]
        return False, (f"{where} : `{name}` sans identifiant (`{route}`) — une route globale sous "
                       "un nom de geste d'élément")
    return None, "aucune route d'édition d'élément"


def _output_naming(f: _AppFiles):
    """L'app nomme-t-elle ses sorties par la BRIQUE COMMUNE (`compose_output_name`) ?

    La convention existe depuis le 2026-08-25, écrite à la demande de Fabien. Mesuré le
    2026-09-11 : **6 apps sur 10** l'utilisaient, et les 4 restantes — anonymizer, describer,
    reader, transcriber — appliquaient chacune la sienne à la main. **Aucun critère ne le
    mesurait**, d'où quinze jours d'invisibilité : la brique était adoptée à 60 % et la grille
    affichait 100 % partout.

    Ce que l'adoption apporte, et pourquoi ça vaut un critère : le nom porte le PROCESS et le
    MODÈLE, donc deux sorties du même fichier par deux modèles se distinguent — c'est la
    condition d'un benchmark interne (demande Fabien, 2026-09-11). Et l'identifiant de card
    rend les entrées d'un ZIP uniques, là où deux items homonymes s'écrasaient.

    ⚠ NON APPLICABLE à une app qui ne produit aucun fichier de sortie : lui reprocher un nom
    qu'elle n'écrit pas désignerait le mauvais défaut.

    ⚠ Depuis le 2026-10-22 (`98e26793`, `ROUTE §10.6` « restes soldés » (a)), une glue place sa
    sortie par le geste du squelette `ctx.output_place`, qui appelle la brique
    (`task_skeleton.TaskContext.output_place`) : c'est la forme CIBLE, pas un contournement. Le
    critère ne cherchait que le nom de la brique dans le code de l'app — il a rougi les cinq apps
    qui avaient adopté le geste et laissé vertes celles qui l'appellent encore à la main (relevé
    du 2026-10-26). Que la glue ne compose pas sa place à la main, c'est
    `tests_task_skeleton_contract` qui le tient, par AST.
    """
    if not f.find(PY + TEMPLATES, r'output_file|result_file|download|\.zip'):
        return None, "aucune sortie produite — le nom de sortie n'a pas d'objet"
    trouve = f.find_code(PY, r'\.output_place\(') or f.find(PY, r'compose_output_name')
    if trouve:
        return True, trouve
    # Le résultat TEXTE déclaré à la fabrique de lot (`output_text=`) est nommé par la brique,
    # au ⬇ d'un élément comme dans le ZIP (`batch_views.ResultArchive`, `compose_output_name`
    # quand l'app ne déclare pas `output_name`). Une vue GÉNÉRÉE ne l'appelle plus elle-même
    # depuis R218 (2026-11-06). Un FICHIER, lui, garde le nom que la glu lui a donné : la forme
    # fichier n'est PAS reconnue ici.
    text_result = f.find_code(VIEWS, _factory_kwarg('make_batch_views', 'output_text'))
    if text_result:
        return True, f"{text_result} (résultat texte nommé par la fabrique : `compose_output_name`)"
    return False, ("sortie nommée à la main — deux modèles produisent le même nom, "
                   "et la comparaison entre eux devient impossible")


def _download_wiring(f: _AppFiles):
    """⬇ Télécharger rendu par la brique commune — QUATRIÈME et dernier jumeau (2026-08-23).

    ⚠ CELUI-CI NE MESURE PAS UN CÂBLAGE JS, ET C'EST TOUT SON INTÉRÊT. Dupliquer, supprimer et
    paramétrer sont des BOUTONS à comportement : leur divergence se voyait dans le JS. Télécharger
    est un LIEN — il n'a aucun handler, donc aucun grep d'`addEventListener` ne pouvait le
    signaler. Sa divergence vivait entièrement dans le GABARIT, et elle y est restée longtemps :
    trois apps recopiaient le même dropdown à la main, deux rendaient un `<button>`+JS contraire
    à §6.3 (et à leur propre déclaration `export_binding`), une postait un FORMULAIRE.

    Ce qu'on exige : le gabarit appelle `{% download_button … %}`, et il ne reste NI dropdown
    écrit à la main, NI handler de clic sur `.download-btn`. Le second membre compte autant que le
    premier — adopter la brique en laissant l'ancien markup à côté donnerait deux boutons.
    """
    brique = f.find_code(TEMPLATES, r'download_button')
    # Dropdown de formats écrit à la main : la marque en est `?format=` dans un `dropdown-item`.
    manuel = f.find_code(TEMPLATES, r'dropdown-item[^>]*\?format=')
    # Un `<a href>` n'a pas de handler : un clic écouté sur `.download-btn` est le signe d'une
    # navigation faite en JavaScript, que §6.3 ne prévoit pas.
    local = f.find_code(JS, r"closest\(\s*['\"][^'\"]*(?<![\w-])\.(?:video-)?download-btn")
    if manuel and brique:
        return False, f"brique adoptée MAIS dropdown manuel subsistant ({manuel}) — deux boutons"
    if local:
        return False, f"navigation en JS sur .download-btn ({local}) — un téléchargement est un lien"
    if brique:
        return True, brique
    if manuel:
        return 'partial', f"{manuel} (dropdown écrit à la main, brique non consommée)"
    return False, None


def _help_about(f: _AppFiles):
    # Durci 2026-08-11 : l'ancien motif `class (Help|About)View` mesurait la PRÉSENCE d'une
    # classe — or 9 apps sur 10 rendaient 500 (templates fantômes), et le seul 200 (converter)
    # re-rendait sa base. La brique commune = onglets du gabarit auto-remplis d'APP_CATALOG +
    # routes /about/ /help/ redirigeant vers l'onglet (common/views.py::AppAboutView).
    brick = f.find(URLS, r'AppAboutView') and f.find(URLS, r'AppHelpView')
    if brick:
        return True, f.find(URLS, r'AppAboutView')
    local = f.find(VIEWS, r'class (Help|About)View')
    if local:
        return 'partial', f"{local} (classe locale — vérifier que son template existe)"
    return False, None


def _user_settings(f: _AppFiles):
    # Durci 2026-08-11 : l'ancien motif `user_settings` matchait un simple import en lecture
    # (imager : volet rendu mais réglages jamais persistés) ET les variables locales
    # `user_settings, _ = UserSettings.objects…` d'anonymizer/enhancer (modèle legacy) —
    # trois faux verts. La preuve d'adoption est l'ÉCRITURE de la brique : sans
    # `save_user_app_settings`, rien ne persiste et le mécanisme est à moitié vivant.
    # 2026-09-27 : la brique du VOLET (`make_panel_settings_views`, `save_panel_settings`)
    # écrit par la même persistance — sans elle au motif, une app portée sur la brique
    # (anonymizer) retombait sur « modèle local ».
    write = f.find(VIEWS, r'save_user_app_settings|make_panel_settings_views|save_panel_settings')
    if write:
        return True, write
    read_only = f.find(VIEWS, r'get_user_app_settings')
    if read_only:
        return 'partial', f"{read_only} (brique en LECTURE seule — aucun save, rien ne persiste)"
    local = f.find(MODELS, r'class UserSettings')
    if local:
        return 'partial', f"{local} (modèle local, pas la brique commune)"
    return False, None


def _declared_setting_names(f: _AppFiles) -> set:
    """Les noms de réglages que l'app DÉCLARE — tous ses schémas (`declared_param_schemas` : imager
    image + vidéo, enhancer média + audio), jamais une liste écrite ici."""
    try:
        from wama.common.utils.param_schema import _pget, declared_param_schemas
        declared = declared_param_schemas(f.app) or {}
    except Exception:
        return set()
    return {_pget(p, 'name') for schema in (declared.get('schemas') or {}).values()
            for p in schema if _pget(p, 'name')}


def _birth_settings_common(f: _AppFiles):
    """Un élément NAÎT par la cascade commune `user_settings.new_element_settings` (2026-10-18).

    La règle (`ROADMAP §23.2quater`) : l'élément naît COMPLET — défauts du schéma ← préférences du
    volet de l'auteur ← ce que le dépôt poste. Le critère `user_settings` ne mesure que l'ÉCRITURE
    des préférences ; mesuré le jour même, 2 apps sur 10 faisaient naître leurs éléments par la
    brique, les autres par une cascade à elles — défauts du schéma recopiés en dictionnaire dans
    `get_user_app_settings`, défauts du schéma SANS les préférences (`applicable_defaults` seul),
    ou un défaut écrit dans la vue à la lecture du POST.

    VRAI : la brique est appelée et aucune cascade locale ne reste ; PARTIEL : brique appelée,
    une voie de création garde sa cascade (transcriber : `batch_create`) ; FAUX : pas de brique.
    Un défaut lu dans le POST n'est compté que pour un réglage DÉCLARÉ au schéma (`restart`,
    `url`, `generation_mode` ne sont pas des réglages).
    """
    paths = f.code_paths()
    brick = f._find_in(paths, r'\bnew_element_settings\(', code=True)
    local = (f._find_in(paths, r"\bget_user_app_settings\(\s*[^,()]+,\s*[^,()]+,\s*\{\s*['\"]",
                        code=True)
             or f._find_in(paths, r'\bapplicable_defaults\(', code=True))
    if not local:
        names = _declared_setting_names(f)
        if names:
            alternatives = '|'.join(sorted(re.escape(n) for n in names))
            local = f._find_in(
                paths, r"\.(?:POST|post)\.get\(\s*['\"](?:" + alternatives + r")['\"]\s*,\s*"
                       r"(?:['\"][^'\"]+['\"]|-?\d|True\b|False\b)", code=True)
    if brick and local:
        return 'partial', f"{brick} + cascade locale restante ({local})"
    if brick:
        return True, brick
    return False, (f"cascade de naissance locale ({local}) — porter sur "
                   "`user_settings.new_element_settings`" if local
                   else "aucun appel de `user_settings.new_element_settings`")


def _queue_manipulation(f: _AppFiles):
    fab = f.find(VIEWS, r'make_queue_manipulation_views')
    if fab:
        return True, fab
    cons = f.find(URLS, r'consolidate')
    if cons:
        return 'partial', f"{cons} (consolidate seul)"
    return False, None


def _queue_piece(f: _AppFiles):
    """La FILE vient-elle de la pièce commune (`common/_queue.html`) — barre, conteneur, entrées et
    état vide d'un seul tenant, plutôt que composés à la main dans la page de l'app ?

    Mesuré depuis le 2026-10-20, jour où la file est devenue une pièce unique (décision de Fabien
    du 19/10, `ROUTE §F3b`). Les critères `queue_entry`, `queue_toolbar`, `batch_card_common`
    mesurent chacun une PIÈCE de la file ; celui-ci mesure le TOUT, et c'est lui que lit la brique
    de page « File » du catalogue (`UIBrick.adoption`, par le mécanisme qui tient le gabarit)."""
    piece = f.find(TEMPLATES, r"common/_queue\.html")
    if piece:
        return True, piece
    if not f.find_code(TEMPLATES, r'class="wama-queue-|common/_queue_(?:entry|toolbar)\.html'):
        return None, None          # aucune file sur les pages de l'app
    return False, "file composée à la main (barre, conteneur, entrées, état vide)"


def _queue_toolbar(f: _AppFiles):
    # La FILE commune (`_queue.html`, 2026-10-20) inclut la barre : l'inclure la prouve.
    tpl = f.find(TEMPLATES, r"common/_queue(?:_toolbar)?\.html")
    srv = f.find(VIEWS, r'apply_queue_sort_filter')
    if tpl and srv:
        return True, f"{tpl} + {srv}"
    if tpl or srv:
        return 'partial', tpl or srv
    return False, None


def _params_modal(f: _AppFiles):
    render = f.find(TEMPLATES + JS, r'WamaParams\.render')
    if render:
        return True, render
    if (f.root / 'params.py').is_file():
        return False, "params.py existe mais WamaParams.render jamais appelé"
    return False, None


def _settings_modal_cycle(f: _AppFiles):
    """Le CYCLE complet de la modale d'élément passe par la brique `WamaParams.settingsModal`.

    Ajouté le 2026-09-15 (demande de Fabien : « s'il manque des critères dans la grille il faut
    les rajouter »). `settings_modal_item` mesure le CONTENU de la modale — généré du schéma par
    `WamaParams.render`, 10/10. Le CYCLE — ouvrir → rendre → enregistrer → fermer — restait
    réécrit à la main dans 8 apps sans qu'aucun critère le voie (`ROUTE §F3`, adoption 2/10
    mesurée le 2026-08-31). Applicable dès que l'app déclare un ouvreur de réglages.
    """
    if not f.find_code(TEMPLATES + JS, r'WamaQueueActions\.onSettings'):
        return None, None
    cycle = f.find_code(TEMPLATES + JS, r'WamaParams\.settingsModal\(')
    if cycle:
        return True, cycle
    render = f.find_code(TEMPLATES + JS, r'WamaParams\.render\(')
    return False, (f"cycle de modale écrit à la main ({render}) — brique `WamaParams.settingsModal`"
                   if render else "ouvreur déclaré, mais aucun cycle de modale par la brique")


def _console(f: _AppFiles):
    blk = f.find(TEMPLATES, r'block console_app_name')
    url = f.find(URLS, r"'console/?'|\"console/?\"")
    if blk and url:
        return True, f"{blk} + {url}"
    if blk or url:
        return 'partial', blk or url
    return False, None


def _btn_order(f: _AppFiles):
    """M1 — ordre canonique ⚙▶⬇⧉🗑 dans le template de card (best effort).

    ⚠ CHAQUE MARQUEUR DOIT ACCEPTER LA FORME COMMUNE AUTANT QUE LA FORME LOCALE, sinon ce
    critère PUNIT l'adoption d'une brique. Vécu deux fois :
      • ▶ : `_cycle_button.html` (include) accepté à côté de `fa-play|fa-redo` ;
      • ⬇ : `download_button` (tag d'inclusion) ajouté le 2026-08-23 — sans lui, les 10 apps
        passaient au ROUGE le jour où le bouton de téléchargement a rejoint le commun, alors que
        rien n'avait disparu de l'écran. Le critère ne cherchait plus l'icône au bon endroit :
        elle avait simplement déménagé dans le partial.
    C'est le défaut symétrique de celui des graphies : là on lisait un motif au lieu d'un
    mécanisme, ici on lit un EMPLACEMENT au lieu d'une présence. Un critère qui mesure du markup
    doit suivre le markup quand il se centralise — sinon il transforme un progrès en régression.
    """
    markers = [r'fa-cog|fa-gear', r'_cycle_button\.html|fa-play|fa-redo',
               r'fa-download|download_button',
               r'fa-copy|fa-clone', r'fa-trash']
    best = None
    for path in f.glob('templates/**/*card*.html') + f.glob('templates/**/index.html'):
        # Commentaires NEUTRALISÉS (2026-09-29) : l'en-tête de la card de l'imager DÉCRIT ses
        # contrats (« ⬇ = brique commune `_download_button.html` ») avant les boutons — la
        # 1ʳᵉ occurrence de ⬇ tombait dans ce commentaire et la card, dans le bon ordre, sortait
        # « ordre non canonique ». Même faux positif que celui que `_sans_commentaires` règle ailleurs.
        text = _sans_commentaires(path.read_text(encoding='utf-8', errors='replace'), '.html')
        pos = [re.search(m, text) and re.search(m, text).start() for m in markers]
        if all(p is not None for p in pos):
            rel = path.relative_to(WAMA_ROOT).as_posix()
            if pos == sorted(pos):
                return True, rel
            best = ('partial', f"{rel} (les 5 boutons présents, ordre non canonique)")
    return best if best else (False, "5 boutons ⚙▶⬇⧉🗑 jamais réunis dans un template de card")


# ── Registres transverses (lecture STATIQUE : le checker ne charge pas Django) ────

_ROOT_CACHE: dict[str, str] = {}


def _wama_text(rel: str) -> str:
    """Contenu d'un fichier sous `wama/` (chaîne vide s'il n'existe pas)."""
    if rel not in _ROOT_CACHE:
        try:
            _ROOT_CACHE[rel] = (WAMA_ROOT / rel).read_text(encoding='utf-8', errors='replace')
        except OSError:
            _ROOT_CACHE[rel] = ''
    return _ROOT_CACHE[rel]


def _registry_block(app: str, rel: str) -> str | None:
    """Corps du bloc `'<app>': { … }` d'un registre déclaré dans `rel`."""
    m = re.search(rf"^(\s*)'{re.escape(app)}':\s*\{{(.*?)^\1\}},", _wama_text(rel), re.S | re.M)
    return m.group(2) if m else None


def _declaring_app(app: str) -> str:
    """L'app dont la DÉCLARATION fait foi pour `app` : elle-même, ou sa SOURCE si c'est une
    jumelle du bac à sable.

    ⚠⚠ MESURÉ le 2026-09-26 (question de Fabien : faire entrer le bac à sable dans la grille).
    Une jumelle `describer_01` sortait à **75 %** contre **99 %** pour sa source — et sur ses
    20 rouges, QUATRE étaient faux : le contrôle lisait le TEXTE d'un registre pendant que le
    bac à sable, lui, injecte la jumelle dans ce même registre AU RUNTIME
    (`inject_sandbox_catalog`, `inject_sandbox_access`). La grille reprochait donc à la jumelle
    une déclaration qu'elle a. Montrer ça à un modérateur, c'est lui mentir.

    ⚠ À N'EMPLOYER QUE pour les déclarations que le bac à sable SERT RÉELLEMENT à la jumelle :
    `APP_CATALOG`, `DEFAULT_APP_ACCESS`, `APP_MODES` (par `get_app_modes`), et depuis le
    2026-10-06 (décision de Fabien : « oui, injecter ») la découverte des modèles — le catalogue
    est lu par `sandbox.declaring_app` partout où une app demande SES modèles, la jumelle tire
    donc dans ceux de sa source. Les registres à CHEMINS (`TRIAD_SPECS`, `GENERIC_APPS`) sont
    injectés pour de vrai (`sandbox.inject_sandbox_registry`) : leurs critères lisent
    l'EXÉCUTION, sans repli. Un registre qu'il ne sert pas (l'outil de création `add_to_<app>`,
    glu écrite à la main) garde un rouge MÉRITÉ. C'est pourquoi ce repli reste posé APPEL PAR
    APPEL et non dans `_registry_block`.
    """
    from wama.common.sandbox import declaring_app
    return declaring_app(app)


def _born_catalog_entry(app: str):
    """La fiche SERVIE d'une app NÉE D'UN MANIFESTE (`app_sandbox create --from-manifest`), ou None.

    Une telle app n'a pas de source dont lire le texte (`_declaring_app` la rend elle-même) : sa
    fiche est calculée à sa naissance depuis les facettes du manifeste, stockée au registre du bac
    à sable et INJECTÉE au démarrage (`sandbox.inject_sandbox_catalog`), comme son accès
    (`inject_sandbox_access`). Lire le texte d'`app_registry.py` lui reprochait une déclaration
    qu'elle a — `catalog_entry`, `filemanager_import` et `access_policy` étaient rouges sur le
    Writer et le Translator (mesuré le 2026-11-06). Même règle que `_declaring_app` : seulement
    pour ce que le bac à sable SERT. Ce qu'est une app née, `sandbox.born_apps` le dit : lu, pas
    réécrit."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import born_apps
    return APP_CATALOG.get(app) if app in born_apps(APP_CATALOG) else None


def _registry_keys(name: str, rel: str) -> set[str]:
    """Clés de PREMIER niveau d'un dict-registre `NAME = { 'app': …, }` (indentation 4)."""
    m = re.search(rf"^{name}\s*[:=].*?\{{(.*?)^\}}", _wama_text(rel), re.S | re.M)
    return set(re.findall(r"^ {4}'([a-z_]+)'\s*:", m.group(1), re.M)) if m else set()


APP_REGISTRY_PY = 'common/app_registry.py'
MODEL_REGISTRY_PY = 'model_manager/services/model_registry.py'
GENERIC_RUNNER_PY = 'studio/services/generic_runner.py'


def _uses_models(f: _AppFiles) -> bool:
    """L'app porte-t-elle des modèles IA ? (converter = ffmpeg/pandoc → F4 non applicable)"""
    return bool(f.glob('utils/model_config.py')
                or f'_discover_{f.app}_models' in _wama_text(MODEL_REGISTRY_PY))


def _f4(fn):
    """Enveloppe un critère F4 : état None (= non applicable) si l'app n'a pas de modèle IA."""
    def wrapped(f: _AppFiles):
        return fn(f) if _uses_models(f) else (None, None)
    return wrapped


def _recursive_import(f: _AppFiles):
    """Import de DOSSIER récursif — PRÉSENCE D'ABORD, non-applicabilité en repli.

    Une adoption vaut toujours (le synthesizer importe un dossier de .txt alors que ses
    `input_types` ne déclarent que 'prompt' : chaque fichier EST un item). L'exemption ne
    joue que sur une ABSENCE : app sans aucune entrée média-fichier déclarée (composer —
    ses fichiers sont des DESCRIPTEURS de batch, un dossier n'a pas d'objet). Verdict
    Fabien 2026-08-13, INCHANGÉ.

    ⚠ LE GESTE A DEUX MOITIÉS, et ce critère les confondait (recalibré le 2026-09-08 —
    la card commune le dit noir sur blanc : « le drop récursif marche même sans ce
    paramètre ») :
      • le DÉPÔT d'un dossier — porté par la brique `WamaImport` pour toute app qui
        l'instancie (elle appelle `WamaFolderImport.collect`), donc acquis depuis le
        portage du 08/09 sans que l'app écrive une ligne ;
      • le CLIC « ou importer un dossier » — l'`<input webkitdirectory>` que la card ne
        rend QUE si l'app déclare `folder_input_id`.
    Un seul motif pour les deux rendait la grille fausse DANS LES DEUX SENS, mesuré ce
    jour-là contre le geste nocturne `<app>.folder_import` : **avatarizer VERT** alors que
    son geste SAUTE (il n'a que le drop, sur un slot mono-fichier), **imager ROUGE** alors
    que la brique lui donne le drop. *Deux moitiés d'un geste ne se mesurent pas par un
    seul motif* — et un vert qui ne se joue pas est pire qu'un rouge.

    Vert = l'affordance de CLIC est offerte (c'est elle que le geste exige) ; partiel = le
    drop seul ; rouge = ni l'un ni l'autre. Le partiel nomme exactement la dette que le
    scénario nomme déjà : « `folder_input_id` non déclaré sur la card d'entrée commune ».

    ⚠ MESURÉ le 2026-09-24 sur l'avatarizer : suivre ce partiel à la lettre (déclarer
    `folder_input_id`) fait passer le geste `<app>.folder_import` de SKIP à ÉCHEC — la card est
    en mode ATTACHE (`depot_cree=False` : un dépôt JOINT le fichier au port, c'est le bouton
    primaire qui crée), donc un dossier de N fichiers ne peut pas créer N éléments, et l'input
    rendu est une affordance MORTE (`WamaImport` attache le premier, refuse les autres). Le
    scénario compte des ÉLÉMENTS créés (`crees == len(temoins)`) : sur une telle card il ne
    peut pas passer. Le partiel poussait vers un vert qui ne se joue pas — l'inverse de ce que
    ce critère avait corrigé le 08/09. Une card en mode attache est donc NON APPLICABLE ici,
    par sa forme d'entrée, comme le composer l'est par ses `input_types`. ⚠ Cette forme se lisait
    au littéral `depot_cree=False` des gabarits ; depuis le 2026-10-19 elle se DÉDUIT de
    l'obligation des ports (`app_registry.entry_form`, rendue par `input_slots`) — le critère la
    lit là, comme la card.
    ⚠ Constat corrigé le 2026-11-10 (inventaire des files) : « attache le premier, refuse les
    autres » n'est plus vrai depuis le 2026-11-03 — le port principal d'une card qui joint garde
    TOUS les fichiers déposés et « Ajouter à la file » crée un élément par fichier, puis un lot
    (`CARD_DESIGN.md §Le LOT n'a PAS de port`, `WamaApp.addToQueue`). Le verdict NON APPLICABLE
    n'a pas été remesuré contre le geste `<app>.folder_import` depuis : point ouvert.
    ✅ Tranché le 2026-11-28 (geste explicite du 2026-11-25 : un dépôt REMPLIT toute card v4, seuls
    « Ajouter » et « Lancer » créent) : un dossier déposé sur une card qui joint remplit son port
    principal de N fichiers et le clic en fait un lot de N — le motif « pas d'objet » est faux, la
    branche NON APPLICABLE des cards qui joignent est RETIRÉE. Mesuré avant le retrait : six cards
    en sortaient par lui seul (avatarizer_01, composer et _01, imager et _01, writer_01) ; elles
    suivent désormais la règle commune (clic → vert, dépôt seul → partiel), l'exemption par
    `input_types` restant la seule.
    """
    # `find_code`, pas `find` (2026-11-28) : l'avatarizer était VERT par le commentaire de son
    # gabarit qui dit « Pas de `folder_input_id` » — la leçon de `find_code` (19/08), restée hors
    # de ce motif.
    clic = f.find_code(TEMPLATES + JS, r'webkitdirectory|folder_input_id|folderInputId')
    if clic:
        return True, clic
    drop = f.find_code(JS + TEMPLATES, r'WamaFolderImport|WamaImport\s*\(')
    from wama.common.app_registry import APP_CATALOG
    kinds = set((APP_CATALOG.get(f.app) or {}).get('input_types') or ())
    if not kinds & {'image', 'video', 'audio', 'document', 'archive', 'pdf'}:
        return None, "aucune entrée média-fichier déclarée (input_types) — import de dossier sans objet"
    if drop:
        return 'partial', (f"dépôt d'un dossier acquis ({drop}) mais l'affordance de CLIC "
                           f"manque : déclarer `folder_input_id` sur la card d'entrée "
                           f"(c'est ce que le geste `{f.app}.folder_import` exige)")
    return False, None


def _card_entree_rendue(f: _AppFiles):
    """Preuve qu'une card d'entrée est RENDUE par le gabarit (None sinon) — gate commun des
    critères d'import (`import_wired`, `import_front`), pour qu'ils exemptent les mêmes surfaces.

    ⚠ La card d'entrée est le plus souvent INCLUSE depuis `common/`, pas écrite dans l'app :
    ne chercher que du markup local répondait « aucune card d'entrée » sur 10 apps qui en ont
    une (converter, transcriber, anonymizer…). Erreur commise en écrivant `import_wired` le
    2026-08-22, et de la MÊME famille que le trou qu'il traque : mesurer l'artefact local au
    lieu de ce qui est réellement rendu. L'inclusion de la brique commune EST le markup.
    """
    return f.find_code(
        TEMPLATES,
        r'_new_item_card(?:_v4)?\.html|data-wama-nic|wama-dropzone|dropzone|type=[\'"]file[\'"]')


def _import_front(f: _AppFiles):
    """La voie d'import est-elle la BRIQUE COMMUNE `WamaImport` (front) ?

    Jumeau d'adoption de `import_wired` : celui-là constate que QUELQUE CHOSE écoute le dépôt
    (n'importe quel JS), celui-ci que c'est la brique commune — la boucle upload →
    consolidation → rafraîchissement n'est plus réécrite par app. Réclamé par le contrôle de
    jonction (« mécanisme de niveau app sans critère de grille ») le jour de la 1ʳᵉ adoption
    par une app EN PLACE (transcriber, 2026-09-07) — avant, seules les apps GÉNÉRÉES la
    chargeaient, et un critère par app n'avait rien à mesurer.

    Même exemption que `import_wired` : sans card d'entrée rendue, rien à importer → `None`.
    L'instanciation vit dans le JS de l'app (transcriber) OU dans le gabarit (apps générées,
    `_app_scripts.html` + bloc inline) — les deux comptent. `find_code` : un commentaire qui
    cite `WamaImport(` (celui qui explique pourquoi on ne l'a PAS encore adopté, typiquement)
    ne doit pas faire passer au vert.

    NON APPLICABLE, en repli seulement (même forme que `recursive_import`) : une card v4 SANS
    port de travail (composer, 2026-09-29). `WamaImport` est la voie d'une ZONE DE DÉPÔT de
    travail ; une telle card n'en a pas — ses entrées passent par les tuiles COMMUNES de ses
    onglets : le port de référence (`wama-input-slots.js`, qui refuse avec `WamaImport.accepts`)
    et le Lot (`WamaBatchImport.previewFile`). Exiger une instance là serait exiger du code
    mort : liée à une zone absente, elle ne branche rien.
    """
    if not _card_entree_rendue(f):
        return None, "aucune card d'entrée rendue — rien à importer"
    ev = f.find_code(TEMPLATES + JS, r'\bWamaImport\s*\(')
    if ev:
        return True, ev
    v4 = f.find_code(TEMPLATES, r'common/_new_item_card_v4\.html')
    if v4:
        from wama.common.templatetags.wama_actions import input_slots
        if not any(s.get('group') == 'travail' for s in input_slots(f.app)):
            return None, (f"card v4 SANS port de travail ({v4}) : ses entrées passent par les "
                          f"tuiles communes de ses onglets (port de référence, Lot) — aucune zone "
                          f"de dépôt à confier à `WamaImport`")
    return False, None


def _import_wired(f: _AppFiles):
    """Zone de dépôt que RIEN n'écoute (trou #26 de la route) — le défaut le plus SILENCIEUX.

    La grille mesurait la PRÉSENCE du markup d'entrée, jamais l'existence d'un écouteur. Or le
    JS d'une app peut exister dans `static/` sans être JAMAIS chargé, si le gabarit n'émet pas
    le bloc `app_scripts` que le socle offre pourtant (`app_modern_base.html:294`). Rien n'est
    chargé, donc rien ne plante : **zéro erreur console**, et aucun critère ne baissait. Mesuré
    le 2026-08-22 sur converter_01 — 0 card créable par 5 voies, grille inchangée.

    ⚠ **La preuve se cherche DANS LE GABARIT** (« ce JS est-il chargé ? »), jamais dans
    l'existence du fichier `.js` — c'est toute la différence, et c'est ce que la grille
    confondait. `find_code` (et non `find`) parce que le gabarit généré porte un `{% comment %}`
    qui CITE `app_scripts` pour l'expliquer : un critère qu'un commentaire fait passer au vert
    devine au lieu de mesurer (même leçon que `inspector_adapters`, 19/08).

    NON APPLICABLE quand aucune card d'entrée n'est rendue (médiathèque, gestionnaire de
    modèles, studio) : il n'y a alors pas de dépôt à écouter. Même exemption que le scénario
    nocturne `<app>.import`, pour que les deux mesures racontent la même histoire.

    N'exige PAS que le dépôt CRÉE l'élément : avatarizer et imager déclarent
    `data-wama-depot="attache"` (le fichier est joint, le bouton primaire crée) et ont bien un
    écouteur. Ce critère mesure « quelque chose écoute », pas « quoi ».
    """
    markup = _card_entree_rendue(f)
    if not markup:
        return None, "aucune card d'entrée rendue — aucun dépôt à écouter"
    # ⚠ Coller à l'IDIOME RÉEL des gabarits, pas à celui qu'on imagine : le projet charge par
    # `{% static_v %}` (cache-busting), et la brique s'appelle `batch-import.js` avec un TIRET.
    # Écrit d'abord avec `static` et `batch_import`, ce motif déclarait le converter en échec
    # alors que son scénario d'import est VERT (mesuré le matin même). C'est ce vert empirique
    # qui a servi de garde-fou : un critère qui contredit une mesure de bout en bout a tort
    # jusqu'à preuve du contraire — on corrige le critère, jamais la mesure.
    charge = f.find_code(
        TEMPLATES,
        r'_app_scripts\.html|block\s+app_scripts|wama-import\.js|batch[-_]import\.js'
        rf'|static(?:_v)?\s+[\'"]{re.escape(f.app)}/js/')
    if charge:
        return True, charge
    return False, f'dépôt rendu ({markup}) mais AUCUNE voie d\'import chargée par le gabarit'


def _has_prompt(f: _AppFiles) -> bool:
    """L'app a-t-elle un champ prompt ? (sinon les critères F6 prompt sont non applicables)

    ⚠ La PRÉSENCE de la clé dans `PROMPT_TARGETS` ne suffit pas : une entrée VIDE est une
    DÉCLARATION D'ABSENCE, pas un champ à traiter. Cas nommé (13/08, décision §16.6 tracée
    dans app_metadata.py) : `PROMPT_TARGETS['synthesizer'] = []` — le `text_content` TTS ne
    doit JAMAIS être traduit (on prononce ce que l'utilisateur a écrit). Exiger la pipeline,
    la skill et l'UI d'enrichissement sur un prompt qui n'existe pas revenait à sanctionner
    la décision elle-même : le gate se lit désormais sur le CONTENU déclaré."""
    if f.find(MODELS, r'^\s*prompt\s*=\s*models\.'):
        return True
    try:
        from wama.common.utils.app_metadata import prompt_targets
        return bool(prompt_targets(f.app))
    except Exception:
        return f.app in _registry_keys('PROMPT_TARGETS', 'common/utils/app_metadata.py')


def _f6_prompt(fn):
    def wrapped(f: _AppFiles):
        return fn(f) if _has_prompt(f) else (None, None)
    return wrapped


# ── F1 / F2 — identité déclarée & entrée ─────────────────────────────────────────

#: Ce que la fiche d'une app doit déclarer pour que son entrée soit typée — lu au texte du registre
#: pour une app à source, à la fiche SERVIE pour une app née d'un manifeste.
_CATALOG_REQUIRED = ('input_types', 'output_types', 'input_extensions')


def _catalog_entry(f: _AppFiles):
    # Une jumelle hérite de la déclaration de sa source : `inject_sandbox_catalog` la clone
    # dans `APP_CATALOG` au runtime (cf. `_declaring_app`).
    declaring = _declaring_app(f.app)
    inherited = f" (hérité de {declaring})" if declaring != f.app else ''
    born = _born_catalog_entry(f.app)
    if born is not None:
        nothing_in = ('input_types', 'input_extensions') if _takes_no_input(f.app) else ()
        missing = [k for k in _CATALOG_REQUIRED if not born.get(k) and k not in nothing_in]
        if missing:
            return 'partial', f"fiche servie de {f.app} (née d'un manifeste) : manquent {', '.join(missing)}"
        return True, (f"APP_CATALOG['{f.app}'] servi, calculé de son manifeste "
                      f"{born.get('from_manifest') or ''} (E/S typées + extensions)")
    block = _registry_block(declaring, APP_REGISTRY_PY)
    if block is None:
        return False, "absente d'APP_CATALOG (identité non déclarée)"
    missing = [k for k in _CATALOG_REQUIRED if not re.search(rf"'{k}'\s*:", block)]
    if missing:
        return 'partial', f"APP_CATALOG['{declaring}'] : manquent {', '.join(missing)}"
    return True, f"{APP_REGISTRY_PY} APP_CATALOG['{declaring}'] (E/S typées + extensions){inherited}"


# ── F3 — preview « PENDANT » (backend câblé ⟷ frontend consommateur) ─────────────

def _during_preview(f: _AppFiles):
    """Émission backend par l'app ⟷ consommation par le front COMMUN (`?side=during`).

    Le consommateur est le suiveur commun `followDuring` de la brique d'aperçu (`media-preview.js`
    depuis le 2026-10-13), tiré par le volet (`wama-inspector.js`, `_startDuring`) ET la
    visionneuse — la mesure lit tout le JS commun, elle ne dépend pas de ce domicile.
    """
    # L'émission se lit par l'API de la brique (publish_partial_text/peaks/…, 13/08) —
    # pas seulement par le flag : un worker qui publie EST la preuve. `PartialFrames` (2026-10-04,
    # le publieur de frames commun) en est une graphie : sans lui, l'anonymizer et l'enhancer
    # passaient ROUGES le jour où ils l'ont adopté — un critère en retard d'un mécanisme. Il
    # publie aussi le SON depuis le 2026-10-20 (composer, synthesizer).
    ev = f.find(PY + TEMPLATES + JS,
                r'during_preview|emit_streaming_peaks|publish_partial|PartialFrames|side=during')
    if not ev:
        return False, None
    front = [p.relative_to(WAMA_ROOT).as_posix()
             for p in sorted((WAMA_ROOT / 'common' / 'static' / 'common' / 'js').glob('*.js'))
             if re.search(r"side=during", p.read_text(encoding='utf-8', errors='replace'))]
    if front:
        return True, f"{ev} ⟷ {', '.join(front)}"
    return 'partial', f"{ev} — émission backend OK, aucun front commun ne lit `?side=during`"


def _params_modal_batch(f: _AppFiles):
    ev = f.find(TEMPLATES + JS, r"batchSettingsModal\(|context\s*:\s*['\"]batch['\"]|renderBatchParams")
    if ev:
        return True, ev
    return False, "modale batch hand-built (WamaParams jamais rendu en contexte batch)"


# ── F4 — modèles IA ──────────────────────────────────────────────────────────────

def _model_discovery(f: _AppFiles):
    # Une jumelle lit les modèles de sa SOURCE (`sandbox.declaring_app`, 2026-10-06) : c'est la
    # découverte de la source qui la sert.
    declaring = _declaring_app(f.app)
    inherited = f" (hérité de {declaring})" if declaring != f.app else ''
    fn = f'_discover_{declaring}_models'
    text = _wama_text(MODEL_REGISTRY_PY)
    if f'def {fn}' not in text:
        return False, f"{fn}() absent de {MODEL_REGISTRY_PY}"
    line = text.count('\n', 0, text.index(f'def {fn}')) + 1
    return True, f"{MODEL_REGISTRY_PY}:{line}{inherited}"


def _model_options_from_catalog(f: _AppFiles):
    """La liste de modèles PROPOSÉE À L'UTILISATEUR dérive-t-elle du CATALOGUE ?

    Critère né du constat mesuré le 2026-08-31 (route F4b) : **1 app sur 10** dérivait ses
    options du catalogue, les 9 autres les portaient en dur — donc un modèle installé
    n'apparaissait nulle part sans édition de code, et RIEN ne le signalait. C'est
    exactement ce qu'une règle de documentation ne sait pas empêcher : *un critère de
    grille, lui, rougit tout seul.*

    Deux adoptions VALENT, parce que ce sont les deux chemins légitimes :
      • déclaratif (cible) — un paramètre déclare `options_source: 'catalog'`, WamaParams
        va chercher les options (`api/models/options/`) ;
      • serveur — la vue appelle `get_registry_models` (voie historique de l'imager vidéo).

    ⚠ Ce que ce critère ne dit PAS : que les options soient FILTRÉES. Lister n'est pas
    pouvoir choisir — le grisage par entrées reste au client (`WamaInputMatch`), sur la
    liste complète. Un jour où une app filtrerait ses options côté serveur, elle passerait
    ce critère tout en cassant l'UX : c'est l'invariant, pas ce critère, qui l'interdit.

    Gate « composant sans hôte → N/A » (2026-09-03, 4ᵉ occurrence du verdict Fabien du
    14/08 — model_help, input_match_ui, model_caps_ui l'avaient, pas lui) : une app SANS
    sélecteur de moteur ne propose aucune liste — la mesure accusait alors la déclaration
    OBLIGATOIRE `<APP>_MODELS` de model_config (checklist AGENTS.md) comme « liste en
    dur » : le describer (cascade interne, zéro select) sortait ROUGE pour un composant
    qu'il n'a pas.

    ⚠ Durci le 2026-10-06 : il était VERT avec un domaine borné par `source` (enhancer, depuis le
    08/09). Une liste tirée du catalogue PAR SOURCE écarte tout modèle installé d'une autre source
    — Swin2SR (`huggingface:…`), lançable, était absent du select de l'enhancer, et la grille ne
    le voyait pas. La route le dit (`ROUTE §F4b` : « filtré par CAPACITÉ, jamais par source ») :
    un domaine par source est désormais PARTIEL, avec le select nommé. Le domaine se lit dans le
    SCHÉMA DÉCLARÉ (`declared_param_schemas`, tous les schémas de l'app) — un motif de texte ne
    résout pas `options_query=MEDIA_SPEC`.
    """
    if not _has_engine_select(f):
        return None, None
    ev = f.find(PARAMS, r"options_source\s*[:=]\s*['\"]catalog['\"]")
    if ev:
        by_source = [name for name, query in _catalog_domains(f.app) if query.get('source')]
        if by_source:
            return 'partial', (f"{ev} — domaine borné par SOURCE ({', '.join(by_source)}) : un "
                               "modèle installé d'une autre source n'y entre pas ; cible = la "
                               "capacité (`task`), jamais la source (ROUTE §F4b)")
        return True, ev
    ev = f.find(VIEWS + PY, r'get_registry_models')
    if ev:
        return 'partial', (f"{ev} — options tirées du catalogue CÔTÉ SERVEUR ; cible = "
                           "déclaration `options_source: 'catalog'` au schéma")
    dur = f.find(PARAMS + MODELS + ['utils/model_config.py'],
                 r"MODEL_CHOICES|_MODELS\s*=\s*\{|choices\s*=\s*\[")
    return False, (f"liste écrite en dur ({dur}) — un modèle installé n'apparaîtra jamais"
                   if dur else "aucune source d'options tirée du catalogue")


def _catalog_domains(app: str) -> list:
    """[(nom, options_query)] des selects peuplés par le catalogue, sur TOUS les schémas déclarés
    de l'app (`declared_param_schemas` — l'accesseur du trou #10 du manifeste : `schema_for_app`
    n'expose que le principal, et une app bi-domaine y perd la moitié de ses champs). [] si
    illisible : on ne conclut pas d'une absence."""
    try:
        from wama.common.utils.param_schema import declared_param_schemas, schema_for_app
        declared = declared_param_schemas(app)
        fields = ([p for s in declared['schemas'].values() for p in (s or [])]
                  if declared and declared.get('schemas') else (schema_for_app(app) or []))
    except Exception:
        return []
    return [(p.get('name'), dict(p.get('options_query') or {})) for p in fields
            if isinstance(p, dict) and p.get('options_source') == 'catalog']


def _hf_cache_routing(f: _AppFiles):
    """Le modèle est-il routé vers SON dossier sans détourner l'environnement ?

    ⚠ CE CRITÈRE MESURAIT L'INVERSE JUSQU'AU 2026-09-04 : il exigeait la présence de
    `HF_HUB_CACHE` (« posé avant import »), c'est-à-dire précisément la mutation que
    `ROADMAP §5b` interdit — elle est globale au processus et emporte les SOUS-DÉPENDANCES
    dans le dossier du modèle. Le jour où les mutations ont commencé à être retirées, la
    grille a donc puni la correction : describer est passé de 100 % à 98 %, transcriber a
    perdu un point. *Un critère doit SUIVRE la règle qu'il mesure quand elle change* —
    4ᵉ occurrence du précédent `btn_order` / `status_vocab` / `batch_card_common`.

    La règle mesurée est celle de §5b, une et indivisible : **le modèle est routé
    explicitement vers son dossier, l'environnement n'est JAMAIS touché**. Deux idiomes
    valent, et le choix est imposé par la lib : `cache_dir=` quand elle l'accepte, sinon
    `poids_locaux()` (téléchargement dans le dossier + chargement par chemin). Et, au-dessus des
    deux, la ROUTE elle-même : poids installés par l'installeur (fichiers déclarés, composants du
    catalogue) et lus par chemin — `AGENTS.md` § LIBRAIRIES ET MODÈLES PAR LA ROUTE.
    """
    # Surface lue = code de l'app + ses backends RÉSOLUS (`_AppFiles.backend_paths`) : le
    # routage `cache_dir=` vit dans le backend, et le backend vit au substrat depuis le 08/09.
    mute = f.find_py(r"os\.environ\[['\"](HF_HUB_CACHE|HUGGINGFACE_HUB_CACHE|HF_HOME)['\"]\]\s*=", code=True)
    if mute:
        return False, (f"mutation d'environnement en {mute} — INTERDITE (ROADMAP §5b) : "
                       "globale au processus, elle emporte les sous-dépendances dans le "
                       "dossier du modèle")
    route = f.find_py(r'cache_dir\s*=|poids_locaux\(', code=True)
    if route:
        return True, route
    # La forme la plus explicite, généralisée le 2026-11-02 (R203, R208, R211) : la ROUTE installe
    # les poids — fichiers DÉCLARÉS du pilote `files`, composants d'une ligne du catalogue — et le
    # backend les lit par CHEMIN, rien ne se télécharge au chargement. Le critère ne la voyait pas :
    # l'enhancer et le reader, portés ce jour-là, sont tombés à « aucun routage explicite ».
    installed = f.find_py(r'\b(declared_files_present|component_paths|installed_snapshot)\(', code=True)
    if installed:
        return True, f"{installed} — poids installés par la route, lus par chemin"
    # 3ᵉ idiome LÉGITIME : l'app lance un SOUS-PROCESSUS et lui donne son propre
    # environnement (`env['HF_HUB_CACHE'] = …` sur un dict passé à subprocess). Ce n'est pas
    # une mutation : l'enfant est isolé, le parent intact. Mesuré sur avatarizer/musetalk —
    # sans cette branche, le critère punissait la bonne pratique (et le garde AST, lui,
    # l'excluait déjà correctement en exigeant `os.environ`).
    enfant = f.find_py(r"env\[['\"](HF_HUB_CACHE|HUGGINGFACE_HUB_CACHE)['\"]\]\s*=", code=True)
    if enfant:
        return True, f"{enfant} — environnement d'un SOUS-PROCESSUS (parent intact)"
    return 'partial', ("aucun routage explicite trouvé (ni `cache_dir=`, ni `poids_locaux()`, "
                       "ni poids installés par la route, ni environnement de sous-processus) — "
                       "le modèle atterrira dans le cache partagé : pas un défaut en soi, mais pas une déclaration")


def _backend_contract(f: _AppFiles):
    """Les backends que l'app RÉSOUT dérivent-ils du contrat commun ?

    Lu sur les backends résolus D'ABORD (`backend_paths`, 08/09) : c'est là que la classe
    est. Le code de l'app vient en second — et hors commentaires : jusqu'au 08/09 la preuve
    du reader était `tests_table_transformer.py:12`, celle de l'enhancer
    `nightly_scenarios.py:22` — un harnais qui cite le contrat n'est pas un backend qui le
    porte. Une preuve qui pointe un test dit surtout qu'on n'a pas regardé au bon endroit.
    """
    ev = (f._find_in(f.backend_paths(), r'\bBaseModelBackend\b', code=True)
          or f._find_in(f.code_paths(), r'\bBaseModelBackend\b', code=True))
    if not ev:
        return False, "aucun backend résolu ne dérive de common/backends/base.py::BaseModelBackend"
    # Piège documenté : l'alias de classe capture la fonction AVANT l'enveloppe
    # `__init_subclass__` → mécanisme présent mais inopérant.
    alias = f.find_py(r'(?m)^\s*load_model\s*=\s*load\b|^\s*unload_model\s*=\s*unload\b', code=True)
    if alias:
        return 'partial', f"{ev} — mais alias de classe en {alias} (enveloppe VRAM court-circuitée)"
    return True, ev


def _backend_packages(f: _AppFiles):
    """Dépendances DÉCLARATIVES (`REQUIRED_PACKAGES`) — sur les backends résolus de l'app,
    pas dans son dossier : 0/10 le 08/09 après l'externalisation, sans qu'une seule
    déclaration ait disparu (elles avaient déménagé avec les classes)."""
    ev = f.find_py(r'REQUIRED_PACKAGES', code=True)
    if ev:
        return True, ev
    if f.backend_paths():
        return False, (f"{len(f.backend_paths())} backend(s) résolu(s), aucun ne déclare "
                       "REQUIRED_PACKAGES")
    return False, "aucun backend résolu (catalogue muet et aucun import de wama.common.backends)"


# ── Chaîne de GÉNÉRATION (marche B, route §10.3) — l'app est-elle COMPOSABLE ? ───────────
#
# Quatre déclarations rendent une app régénérable par la chaîne codegen ; jusqu'au
# 2026-09-03 la grille n'en mesurait AUCUNE (constat Fabien — les deux seuls adoptants,
# converter et reader, sont précisément les deux apps passées par la chaîne). La doctrine
# reste « la grille mesure le DÉCLARÉ, le roundtrip le PROJETABLE » : ces critères mesurent
# les déclarations CÔTÉ APP qui rendent les facettes processing/inspector/tool_api
# projetables — jamais le verdict du roundtrip lui-même.

#: Où une app RÉSOUT son backend (ses tâches, ses workers, son paquet `backends`, ses utilitaires)
#: — pas ses tests, qui citent les portes pour les éprouver.
ROUTING_CODE = TASKS + ['backends/*.py', 'utils/*.py']


#: Modules du paquet `wama.common.backends` qui ne SONT PAS des backends (portes, bases, outils).
NOT_BACKEND_MODULES = {'manager', 'base', 'tts_base', 'image_generation_base', 'detection_base',
                       'speech_to_text_base', 'ocr_base', 'vendor'}


def _backend_instantiated_by_path(f: _AppFiles):
    """Preuve `fichier:ligne` d'un backend du substrat INSTANCIÉ par son module
    (`from wama.common.backends import anonymize` puis `anonymize.Anonymize(…)`), ou None.

    Angle mort de la garde d'adoption (`tests_backend_adoption`), qui ne compte que les
    `from … import Classe` : l'anonymizer instanciait YOLO ainsi, à côté de SAM3 résolu par le
    catalogue (relevé le 2026-10-06 en recalant ce critère)."""
    text = _sans_commentaires(f.text(ROUTING_CODE), '.py')
    modules = {m for m in re.findall(r'from\s+wama\.common\.backends\s+import\s+(\w+)', text)
               if m not in NOT_BACKEND_MODULES}
    for module in sorted(modules):
        ev = f.find_code(ROUTING_CODE, rf'\b{module}\.[A-Z]\w*\(')
        if ev:
            return ev
    return None


def _backend_routes(f: _AppFiles):
    """Le ROUTAGE vers le backend est-il DÉCLARÉ, et LU par une porte commune ?

    Recalé le 2026-10-06 (décision de Fabien). Ce critère ne connaissait qu'une déclaration,
    `backends/__init__.ROUTES` (nature → callable, marche B1) : il rougissait sur les sept apps
    dont les process choisissent leur backend par le MODÈLE — ce qu'aucune `ROUTES` ne dit, et
    ce que `397cbe25` a tranché : « les ROUTES sont la décision de routage d'APP (nature →
    fonction), PAS le lien modèle → backend », qui vit au catalogue (le modèle porte son moteur,
    le backend s'en dérive). Leur imposer des `ROUTES` aurait été une déclaration fictive,
    doublon du catalogue. Il connaissait encore moins la LECTURE : le converter était vert sur
    des `ROUTES` que sa tâche contournait par un `if/elif` (déclaration morte, R106).

    Deux déclarations légitimes, chacune lue par SA porte commune :
      - par NATURE d'entrée : `ROUTES` (chemins en CHAÎNES, la jumelle résout ses copies), lues
        par `backends.manager.route_for_nature` ;
      - par MODÈLE : le catalogue, par `backend_for_key` / `backend_for_model`.
    PARTIEL : des `ROUTES` que rien ne lit, des cibles en objets importés, ou une table
    moteur → classe écrite dans l'app (elle redit le `ENGINE` que chaque backend déclare).
    `tasks_gen` compose le corps d'un process routé par NATURE, et depuis le 2026-10-08 celui
    d'un process routé par MODÈLE quand le schéma choisit par TÂCHE et que le résultat est un
    texte déclaré (porte `backend_instance_for_key` + `run_contract`) ; un autre reste un trou de
    glu nommé (marche B, rôle `backend`) — ce critère mesure la DÉCLARATION.
    """
    ev = f.find_code(['backends/__init__.py'], r'(?m)^ROUTES\s*[:=]')
    if ev:
        text = _sans_commentaires(f.text(['backends/__init__.py']), '.py')
        m = re.search(r'(?m)^ROUTES\s*[:=][^{]*\{(.*?)\}', text, re.S)
        # cible non-chaîne = « ': identifiant » (une clé-chaîne suivie d'un objet importé)
        if m and re.search(r"""['"]\s*:\s*[A-Za-z_]""", m.group(1)):
            return 'partial', f"{ev} — cibles en OBJETS importés, pas en chaînes (la jumelle ne peut pas résoudre ses copies)"
        door = f.find_code(ROUTING_CODE, r'\broute_for_nature\(')
        if not door:
            return 'partial', (f"{ev} — ROUTES déclarées mais LUES par aucune porte "
                               "(`route_for_nature`) : déclaration morte, aiguillage écrit à la main")
        return True, f"{ev} lues par {door} (routage par NATURE)"
    # Les portes du catalogue : la classe (`backend_for_key` / `_model`), l'instance prête de la
    # porte de LANCEMENT (`backend_instance_for_key`, 07/10 — le reader y passait depuis, et
    # restait rouge : un critère en retard d'un mécanisme), et la table moteur → classe DÉRIVÉE
    # des `ENGINE` pour un dispatch hors Django (`engine_classes`, synthesizer, 2026-10-12).
    catalog = f.find_code(ROUTING_CODE, r'\b(?:backend_for_(?:key|model)|backend_instance_for_key'
                                        r'|engine_classes)\(')
    if catalog:
        by_path = _backend_instantiated_by_path(f)
        if by_path:
            return 'partial', (f"{catalog} passe par le catalogue, mais {by_path} instancie un "
                               "backend par son CHEMIN de module : ce process-là ne passe par "
                               "aucune porte")
        return True, f"{catalog} (routage par MODÈLE : le catalogue)"
    table = f.find_code(['backends/*.py'], r'(?m)^\w*BACKENDS\s*=\s*\{')
    if table:
        return 'partial', (f"{table} — table moteur → classe écrite dans l'app : le moteur vient "
                           "bien du catalogue, mais la classe ne se DÉRIVE pas de la déclaration "
                           "`ENGINE` des backends (porte `backend_for_model`)")
    if f.glob('backends/*.py'):
        return False, "paquet backends/ présent sans routage déclaré (ni ROUTES, ni porte du catalogue)"
    # ⚠ Depuis le 08/09 les CLASSES vivent au substrat (397cbe25) : une app sans paquet n'a donc
    # plus « le moteur enfoui » — elle a des backends résolus et pas de routage déclaré.
    resolus = f.backend_paths()
    if resolus:
        return False, (f"{len(resolus)} backend(s) résolu(s) au substrat, aucun routage déclaré "
                       "dans l'app (ni ROUTES, ni porte du catalogue)")
    return False, "aucun paquet backends/ ni backend résolu — moteur enfoui dans tasks/utils"


def _task_skeleton(f: _AppFiles):
    """La tâche d'ITEM passe-t-elle par la brique `run_item_task` (marche A2a) ?

    Gardes, progress, chrono, statuts, ETA, console, notifications d'un seul mouvement —
    l'app ne fournit que sa glu `process(item, ctx)`. Une tâche hand-rolled réécrit tout
    cela (chaque pièce est mesurée ailleurs : crash_redelivery_guard, eta_seeded…), mais
    `tasks_gen` ne sait COMPOSER que la forme squelette : sans elle, la facette processing
    reste CREATE-ONLY. Les tâches d'ENRICHISSEMENT (analyze/enrich — ni statut ni progress)
    sont hors contrat par décision (skill /port-app §1.5) : le critère ne regarde que la
    présence du squelette quelque part dans les tâches, jamais leur exhaustivité.
    """
    ev = f.find_code(TASKS, r'run_item_task')
    if ev:
        return True, ev
    return False, "tâche d'item hand-rolled — gardes/progress/ETA réécrits (brique task_skeleton)"


def _detail_spec(f: _AppFiles):
    """Registration du détail en SPEC-DONNÉE (`register_app_detail_spec`, marche A3a).

    `inspector_adapters` mesure QUE le volet est câblé ; celui-ci mesure la FORME : une
    spec-donnée se projette au manifeste (facette inspector régénérable), un adapter code
    ne se projette pas. L'adapter code reste LÉGITIME pour une logique irréductible — en
    COMPLÉMENT de la spec, pas à sa place → 'partial' quand il est seul.
    """
    ev = f.find_code(APPS_PY, r'register_app_detail_spec')
    if ev:
        return True, ev
    if f.find_code(APPS_PY, r'register_app_detail\b'):
        return 'partial', "détail en adapter CODE seul — non projetable au manifeste (A3a : register_app_detail_spec)"
    return False, "aucune registration de détail dans apps.py"


def _triad_specs(f: _AppFiles):
    """La triade tool_api est-elle CONSTRUITE de la déclaration (`TRIAD_SPECS`, marche A4) ?

    `tool_api` (F1) mesure l'EXPOSITION au registre runtime ; celui-ci mesure la FORME.
    Une entrée TRIAD_SPECS est régénérable ; une triade code main reste légitime quand elle
    porte une VRAIE logique (routage, purge — ex. transcriber) : 'partial' et jamais un
    rouge, parce que le distinguo conventionnelle/logique ne se mesure pas mécaniquement
    (un rouge inviterait à démonter une logique irréductible pour verdir un chiffre).
    """
    try:
        from wama.tool_api import TOOL_REGISTRY, TRIAD_SPECS
    except Exception as e:
        return None, f'import tool_api impossible : {e!r}'
    if f.app in TRIAD_SPECS:
        return True, f"tool_api.py TRIAD_SPECS['{f.app}'] (triade construite à l'import)"
    if f'start_{f.app}' in TOOL_REGISTRY or f'get_{f.app}_status' in TOOL_REGISTRY:
        return 'partial', "triade code main — conventionnelle ? → la porter à TRIAD_SPECS ; à vraie logique ? écart assumé"
    return False, 'aucune triade exposée (voir critère tool_api)'


def _tool_routes(f: _AppFiles):
    """Chaque route d'ACTION de l'app (un chemin `api/…`) a-t-elle son outil d'assistant ?

    La mesure est celle de l'API entière (`tool_api.route_coverage`, lue aussi par la page du
    catalogue et tenue par le budget de `tests_tool_api_coverage`), ramenée à l'app ; une jumelle
    se lit sur sa source, comme ses outils. Non applicable à une app sans route d'action : ses
    gestes de card et de lot passent par les fabriques, que la triade et les verbes transverses
    couvrent (`tool_api`, `triad_specs`)."""
    try:
        from wama.common.app_registry import APP_CATALOG
        from wama.tool_api import route_coverage
        page = (APP_CATALOG.get(f.app) or {}).get('generated_from') or f.app
        row = next((r for r in route_coverage()['pages'] if r['page'] == page), None)
    except Exception as e:
        return None, f'lecture des routes impossible : {e!r}'
    if row is None:
        return None, "aucune route d'action (`api/…`) hors des fabriques"
    done, left = row['with_tool'], row['without_tool']
    if not left:
        return True, f"{len(done)} route(s) d'action, chacune avec son outil (tool_api.ROUTE_TOOLS)"
    return ('partial' if done else False,
            f"{len(left)} route(s) d'action sans outil sur {len(done) + len(left)} : "
            f"{', '.join(left)} (skill /api-outils)")


# ── F6 — prompts & contrat tool_api ──────────────────────────────────────────────

def _prompt_skill(f: _AppFiles):
    files = sorted((WAMA_ROOT / 'common' / 'prompt_skills').glob(f'{f.app.replace("_", "-")}*.md'))
    if files:
        return True, ', '.join(p.relative_to(WAMA_ROOT).as_posix() for p in files)
    return False, f"aucun common/prompt_skills/{f.app}-*.md (fallback default-<kind>)"


def _tool_api_item_id(f: _AppFiles):
    """Contrat exigé par build_generic_runner : add_to_<app> doit retourner `item_id`.

    Le critère lit ce qui est SERVI — l'outil au registre —, jamais la déclaration de la source par
    repli (garde `SANS_REPLI` de `tests_sandbox_coherence`). Depuis le 2026-11-26, l'outil de TOUTE
    app — réelle, jumelle, née d'un manifeste — est DÉRIVÉ de sa card (`tool_api._card_creator`) :
    une fonction construite au chargement, sans `def` de niveau module, dont le corps commun
    (`_deposit_on_card`) rend la clé. Un outil écrit à la main se lit encore à son `def`."""
    text = _wama_text('tool_api.py')
    try:
        from wama.tool_api import TOOL_REGISTRY
        fn = TOOL_REGISTRY.get(f'add_to_{f.app}')
    except Exception:
        fn = None
    if getattr(getattr(fn, '__code__', None), 'co_qualname', '') == '_card_creator.<locals>.creator':
        body = re.search(r"^def _deposit_on_card\b.*?(?=^def |\Z)", text, re.S | re.M)
        if body and re.search(r"""['"]item_id['"]""", body.group(0)):
            line = text.count('\n', 0, body.start()) + 1
            return True, (f"add_to_{f.app} SERVI, dérivé de la card (`_card_creator`, corps "
                          f"`_deposit_on_card` tool_api.py:{line}, retourne 'item_id')")
        return False, "le corps du créateur dérivé (`_deposit_on_card`) ne retourne pas 'item_id'"
    m = re.search(rf"^def add_to_{f.app}\b.*?(?=^def |\Z)", text, re.S | re.M)
    if not m:
        alias = re.search(rf"^add_to_{f.app}\s*=\s*(\w+)", text, re.M)
        if not alias:
            return False, f"add_to_{f.app} introuvable dans tool_api.py"
        m = re.search(rf"^def {alias.group(1)}\b.*?(?=^def |\Z)", text, re.S | re.M)
        if not m:
            return 'partial', f"add_to_{f.app} = alias {alias.group(1)} (corps non retrouvé)"
    line = text.count('\n', 0, m.start()) + 1
    if re.search(r"""['"]item_id['"]""", m.group(0)):
        return True, f"tool_api.py:{line} (retourne 'item_id')"
    # Un alias qui DÉLÈGUE (`@wraps(create_image)` puis `return create_image(…)`) : depuis le
    # 2026-10-06 (`1ffa1431`) les créateurs rendent la clé EUX-MÊMES et les alias ne la recopient
    # plus. Le critère lisait le seul corps de l'alias — rouge ×4 sur un contrat tenu.
    delegate = re.search(r"^\s*return\s+(\w+)\(", m.group(0), re.M)
    if delegate:
        target = re.search(rf"^def {delegate.group(1)}\b.*?(?=^def |\Z)", text, re.S | re.M)
        if target and re.search(r"""['"]item_id['"]""", target.group(0)):
            target_line = text.count('\n', 0, target.start()) + 1
            return True, (f"tool_api.py:{line} → {delegate.group(1)} (tool_api.py:{target_line}, "
                          f"retourne 'item_id')")
    return False, f"tool_api.py:{line} — add_to_{f.app} ne retourne pas 'item_id' (studio KO)"


# ── F7 — permissions & scope données ─────────────────────────────────────────────

def _access_policy(f: _AppFiles):
    # `inject_sandbox_access` injecte la jumelle dans DEFAULT_APP_ACCESS au runtime : c'est la
    # déclaration de sa SOURCE qui fait foi (cf. `_declaring_app`).
    declaring = _declaring_app(f.app)
    inherited = f" (hérité de {declaring})" if declaring != f.app else ''
    if _born_catalog_entry(f.app) is not None:
        # Née d'un manifeste : la règle UNIQUE du bac à sable, injectée au démarrage (R202).
        from wama.accounts.permissions import DEFAULT_APP_ACCESS
        if f.app in DEFAULT_APP_ACCESS:
            return True, (f"DEFAULT_APP_ACCESS['{f.app}'] servi — la règle du bac à sable "
                          "(`sandbox.inject_sandbox_access`)")
        return False, f"{f.app} : aucune règle d'accès servie"
    m = re.search(r'DEFAULT_APP_ACCESS\s*=\s*\{(.*?)\n\}',
                  _wama_text('accounts/permissions.py'), re.S)
    if m and re.search(rf"'{declaring}'\s*:", m.group(1)):
        return True, f"accounts/permissions.py DEFAULT_APP_ACCESS['{declaring}']{inherited}"
    return False, "absente du seed DEFAULT_APP_ACCESS (gating d'app non déclaré)"


def _access_guard_routes(f: _AppFiles):
    """Chaque route MONTÉE de l'app est-elle jugée pour elle par `AppAccessMiddleware` ?
    Remplace le 2026-11-05 (R215) le critère `app_access_view`, qui exigeait le décorateur sur au
    moins une vue : il le trouvait sur une à sept vues selon l'app, et la décision qu'il redisait
    était celle du middleware. Ce qui se mesure ici est ce qui rend la garde centrale suffisante."""
    from wama.accounts.permissions import unguarded_routes
    try:
        missed = unguarded_routes(f.app)
    except Exception as exc:                                  # resolver indisponible
        return False, f"routes illisibles : {exc}"
    if missed is None:
        return None, "aucune route montée sous un espace de noms de l'app"
    if missed:
        shown = ', '.join(f"{p} → {a}" for p, a in missed[:3])
        return False, f"{len(missed)} route(s) hors de la garde : {shown}"
    return True, "accounts/middleware.py AppAccessMiddleware (toutes les routes : accounts/permissions.py unguarded_routes)"


# ── F8 — nœud studio ─────────────────────────────────────────────────────────────

#: Les PORTES de la brique d'auto-sélection (`auto_model`), en un seul motif pour les deux critères
#: qui la mesurent : `launch_model_choice`, `play_model_choice` (13/12) et
#: `model_for_task` délèguent à `resolve_model_choice`, qui délègue à `select_model_id`. Écrit deux
#: fois jusqu'au 2026-12-26, le motif les ignorait : describer et synthesizer, portés, sortaient ROUGES.
_DRAW = (r'select_model(_id)?|resolve_model_choice|launch_model_choice|play_model_choice'
         r'|model_for_task')


def _select_model(f: _AppFiles):
    """L'app confie-t-elle son choix AUTOMATIQUE de modèle à la brique commune ?

    Non applicable quand il n'y a rien à choisir automatiquement : pas d'option « auto »
    et aucun sélecteur maison. L'enhancer, par exemple, laisse l'utilisateur désigner son
    moteur — lui reprocher de ne pas appeler `select_model()` reviendrait à exiger une
    fonctionnalité qu'il n'a pas, pas à combler un trou.

    Reste KO le cas qui compte : une app qui SÉLECTIONNE, mais avec sa propre cascade
    (sonde VRAM maison, seuils écrits en dur) au lieu de la brique — c'est là que les
    deux mécanismes divergent en silence.
    """
    # `resolve_model_choice` = la brique commune d'AUTO-SÉLECTION (auto_model, 02/09) qui
    # DÉLÈGUE à select_model_id — l'adopter, c'est adopter la brique. Ce critère et elle
    # sont nés le même jour dans deux instances : sans cette ligne, l'adoptant le plus
    # conforme (résolution au lancement, domaine du schéma) sortait ROUGE.
    # Surface = code de l'app + backends résolus (08/09) : une sonde VRAM maison qui a
    # déménagé au substrat avec sa classe tourne toujours dans le processus de l'app.
    # `couvrir_classes` = la brique commune de COUVERTURE (`model_coverage`) : `select_model()` ne
    # choisit qu'UN modèle, elle choisit la combinaison qui couvre un jeu de classes — l'anonymizer
    # y délègue depuis le 12/08 et n'a plus d'autre sélecteur depuis le retrait R117 (2026-10-12).
    # Sans elle ici, sa déclaration (`select_best_models_by_precision`) restait lue « maison ».
    adopted = f.find_py(rf'\b({_DRAW}|couvrir_classes)\b', code=True)
    if adopted:
        return True, adopted

    # Sélecteur MAISON : soit une sonde VRAM écrite à la main, soit une fonction de choix.
    probe = f.find_py(r'nvidia-smi|mem_get_info|free_vram', code=True)
    chooser = f.find_py(r'def (select|choose|_select|_auto)\w*model|def select_best', code=True)
    home_made = probe or chooser
    if home_made:
        # Un sélecteur qui lit DÉJÀ le catalogue n'est pas une source concurrente : il peut
        # être un sur-ensemble légitime (l'anonymizer combine plusieurs modèles pour couvrir
        # un jeu de classes ; la brique commune n'en choisit qu'un). On le distingue du
        # sélecteur qui se fabrique sa propre vérité.
        reads_catalog = f.find_py(r'model_manager|AIModel', code=True)
        if reads_catalog and not probe:
            return 'partial', (f"sélecteur maison en {home_made}, mais alimenté par le "
                               f"catalogue ({reads_catalog}) — sur-ensemble, pas doublon")
        return False, f"sélecteur maison en {home_made} — concurrent de select_model()"

    if not f.find(PARAMS + ['utils/model_config.py'], r"['\"]auto['\"]"):
        return None, None
    return False, "option « auto » exposée mais résolue hors de la brique commune"


def _quality_intent(f: _AppFiles):
    """Le curseur rapide/qualité est-il DÉCLARÉ au schéma ET PASSÉ au tirage ?

    Chantier C (Fabien, 15/09 : le curseur se généralise à toutes les apps média). Mesuré le
    20/09 : `select_model` rend VERT sur la seule présence de l'appel — imager, composer, reader
    et transcriber appelaient la brique SANS lui passer l'intention, et rien ne le voyait.

    Non applicable quand il n'y a rien à arbitrer : pas d'option « auto » ni de curseur
    (enhancer désigne son moteur, describer ne choisit aucun modèle).
    """
    # La forme DÉCLARÉE en dictionnaire (`'type': 'intent'`) est celle du schéma GÉNÉRÉ — la grille
    # ne voyait que `intent_param(` / `type='intent'` et tenait les jumelles pour sans curseur.
    declared = f.find(PARAMS, r"intent_param\(|type=['\"]intent['\"]|['\"]type['\"]\s*:\s*['\"]intent['\"]")
    # PASSÉ = dans l'APPEL de la brique (tirage ou couverture), pas n'importe où : une migration
    # ou un champ de modèle nommé `quality_intent` ne prouve rien (1re version, mesurée :
    # synthesizer/avatarizer « prouvés » par leur migration). Commentaires neutralisés (code=True)
    # — les appels s'étalent sur plusieurs lignes commentées, avec des parenthèses dedans.
    # `quality_intent=` explicite, ou `item=` : depuis le 20/09 `resolve_model_choice(item=…)`
    # lit le curseur de l'item lui-même (`quality_intent_of`) — l'intention voyage sans être nommée.
    # Un niveau de parenthèses imbriquées toléré : `resolve_model_choice((gen.model or '').strip(),
    # …, item=generation)` fermait le motif avant `item=` (mesuré : imager et composer « jamais
    # passé » alors qu'ils passaient).
    passed = f.find_py(rf"(?<!def )\b({_DRAW}|couvrir_classes)\("
                       r"(?:[^()]|\([^()]*\))*\b(quality_intent|item)\s*=", code=True)
    resolves = f.find_py(rf"\b({_DRAW})\(", code=True)
    if declared and passed:
        return True, f"{declared} ; passé : {passed}"
    if declared and not resolves:
        # Une app SANS modèle à tirer (converter : le curseur décline en réglages d'encodage)
        # DÉCLINE le curseur elle-même : déclaré ET lu dans son code = adopté. Sans lecteur, le
        # curseur est un décor.
        # Une LECTURE, pas une occurrence : le nom seul se trouve aussi dans une migration ou un
        # champ de modèle (mesuré : converter « prouvé » par sa migration 0012).
        read = f.find_py(r"\b(read_quality_intent|quality_intent_of)\(|"
                         r"\.get\(\s*['\"]quality_intent['\"]", code=True)
        if read:
            return True, f"{declared} ; décliné localement : {read}"
        return False, f"curseur déclaré ({declared}) mais jamais lu"
    if declared:
        return False, f"curseur déclaré ({declared}) mais jamais passé au tirage"
    if resolves or f.find(PARAMS + ['utils/model_config.py'], r"['\"]auto['\"]"):
        return False, f"choix automatique ({resolves or 'option « auto »'}) sans curseur rapide/qualité au schéma"
    return None, None


def _model_caps_canonical(f: _AppFiles):
    """Les modèles de l'app entrent-ils au catalogue en vocabulaire CANONIQUE ?

    ⚠ Se mesure dans la DÉCOUVERTE (`model_registry._discover_<app>_models`), PAS dans le
    `model_config.py` de l'app. La frontière est délibérée et documentée : l'app déclare dans
    SON vocabulaire (`type`, `mode`, `supports_cloning`…), la découverte traduit vers le
    tronc commun, et `AIModel.capabilities` est la source unique que tout le monde lit
    (INPUT_MODEL_MATCHING.md). Une première version de ce critère cherchait le vocabulaire
    canonique dans les fichiers de l'app : elle sanctionnait une architecture correcte.

    `inputs_required`/`inputs_optional` est la clé qui compte — c'est elle qui alimente
    l'appariement entrée↔modèle et le grisage des moteurs incompatibles.
    """
    text = _wama_text(MODEL_REGISTRY_PY)
    declaring = _declaring_app(f.app)       # une jumelle : la découverte de sa source la sert
    m = re.search(rf"^    def _discover_{declaring}_models\b.*?(?=^    def |\Z)", text, re.S | re.M)
    if not m:
        return False, f"_discover_{declaring}_models() absent de {MODEL_REGISTRY_PY}"
    body, line = m.group(0), text.count('\n', 0, m.start()) + 1
    missing = [k for k, rx in (('task', r"'task'"),
                               ('modalities', r"'modalities'"),
                               ('inputs_required/optional', r"inputs_required|inputs_optional"))
               if not re.search(rx, body)]
    inherited = f" (hérité de {declaring})" if declaring != f.app else ''
    if missing:
        return 'partial', f"{MODEL_REGISTRY_PY}:{line}{inherited} — manquent {', '.join(missing)}"
    return True, f"{MODEL_REGISTRY_PY}:{line} (task + modalities + inputs_*){inherited}"


def _vram_unloader(f: _AppFiles):
    """L'app sait-elle rendre sa VRAM au reclaim cross-app ?

    Trois voies légitimes, dans cet ordre de préférence :
      1. **automatique** — ses backends dérivent de `BaseModelBackend`, qui enregistre
         l'unloader de l'app au premier `load()` (`common/backends/base.py::_track_live`) ;
      2. **explicite** — `register_vram_unloader` dans `apps.py::ready()`, pour ce qui vit
         hors backend (modèle en variable de module, pipeline caché) ;
      3. **réservation** — `vram_reservation`, pour les modèles HORS PROCESS (sous-processus).

    Non applicable à une app qui ne charge RIEN en process : le synthesizer délègue tout au
    service TTS (aucun `torch`/`from_pretrained` chez lui) — y exiger un unloader ferait
    libérer de la VRAM qu'il ne détient pas.
    """
    explicit = f.find_code(PY, r'register_vram_unloader|vram_reservation')
    if explicit:
        return True, explicit
    # Voie 1 : lue sur les backends RÉSOLUS (08/09) — la classe qui dérive du contrat est au
    # substrat ; et hors commentaires, pour ne plus produire « automatique via
    # nightly_scenarios.py » (enhancer, 08/09).
    auto = (f._find_in(f.backend_paths(), r'\bBaseModelBackend\b', code=True)
            or f._find_in(f.code_paths(), r'\bBaseModelBackend\b', code=True))
    if auto:
        return True, f'automatique via BaseModelBackend ({auto})'
    if not f.find_py(r'(?m)^\s*import torch|^\s*from torch|from_pretrained', code=True):
        return None, None
    return False, "modèle résident sans unloader : ni BaseModelBackend, ni register_vram_unloader"


def _filemanager_import(f: _AppFiles):
    """Réception de « Envoyer vers app » — BRIQUE COMMUNE depuis 2026-07-30.

    Le listener `wama:fileimported` était recopié à l'identique dans chaque app (7 copies,
    3 apps oubliées au passage). Il vit désormais dans `wama-app-base.js`, monté globalement,
    et cible l'app via `window.WAMA_CURRENT_APP`. Une app est donc conforme dès qu'elle est
    dans `APP_CATALOG` — c'est lui qui résout `current_app` côté contexte.
    """
    if 'wama:fileimported' not in _wama_text('common/static/common/js/wama-app-base.js'):
        return False, 'brique commune absente de wama-app-base.js'
    if (_born_catalog_entry(f.app) is None
            and _registry_block(_declaring_app(f.app), APP_REGISTRY_PY) is None):
        return False, "absente d'APP_CATALOG → window.WAMA_CURRENT_APP ne résout pas"
    own = f.find(JS, r"addEventListener\('wama:fileimported'")
    if own:
        return True, f'brique commune + intégration enrichie {own}'
    return True, 'brique commune wama-app-base.js (générique via WAMA_CURRENT_APP)'


def _generic_apps_runtime() -> dict:
    """`GENERIC_APPS` tel que l'EXÉCUTION l'expose — jumelles injectées comprises (2026-10-06,
    `sandbox.inject_sandbox_registry`). Le texte du fichier ne dit plus la vérité pour elles."""
    try:
        from wama.studio.services.generic_runner import GENERIC_APPS
        return GENERIC_APPS
    except Exception:
        return {}


def _studio_runnable(f: _AppFiles):
    if f.app in _generic_apps_runtime():
        return True, f"{GENERIC_RUNNER_PY} GENERIC_APPS['{f.app}']"
    if _declaring_app(f.app) != f.app:
        # Jumelle non injectée : la règle d'injection l'écarte quand elle n'a pas d'outil de
        # création — le nœud ne pourrait pas tourner (`generic_runner._twin_can_create`).
        return False, (f"nœud non injecté : aucun outil de création add_to_{f.app} (la glu de "
                       f"création n'est pas encore générée depuis le manifeste)")
    return False, None


def _studio_params(f: _AppFiles):
    conf = _generic_apps_runtime().get(f.app)
    if conf is None:
        return False, "absente de GENERIC_APPS (nœud studio non câblé)"
    module, attr = conf.get('params_module'), conf.get('params_attr')
    if not (module and attr):
        return False, 'params_module / params_attr non déclarés'
    rel = module.replace('wama.', '', 1).replace('.', '/') + '.py'
    text = _wama_text(rel)
    if not text:
        return False, f"module {module} introuvable"
    if not re.search(rf"^{attr}\s*[:=]", text, re.M):
        return False, f"{module}.{attr} absent"
    return True, f"{rel}::{attr}"


CRITERIA: list[Criterion] = [
    # ── F1 identité / intégration transverse ──
    Criterion('tool_api', 'F1', 'Triade tool_api (add_to/start/get_status) au TOOL_REGISTRY', _tool_api_triad,
              mechanism='tool_api'),
    Criterion('console', 'F1', 'Console app (bloc + endpoint)', _console,
              mechanism='console'),
    Criterion('help_about', 'F1', 'Aide / À-propos (brique commune AppAboutView/AppHelpView)',
              _help_about),
    Criterion('catalog_entry', 'F1', "Identité APP_CATALOG (E/S typées + input_extensions)",
              _catalog_entry),
    # ── F2 entrée ──
    # La card v4 (`_new_item_card_v4.html`, CARD_DESIGN §11.11) est la même card commune, en
    # onglets de ports : 1ʳᵉ app en place le 2026-09-29 (avatarizer). Sans ce `(?:_v4)?`, porter
    # une app en v4 la faisait passer ROUGE sur la card qu'elle venait d'adopter.
    Criterion('new_item_card', 'F2', "Card d'entrée commune _new_item_card",
              lambda f: _present(f, TEMPLATES, r"common/_new_item_card(?:_v4)?\.html"),
              mechanism='new_item_card'),
    Criterion('queue_entry', 'F2', 'Entrée de file commune (_queue_entry : card seule OU lot)',
              _queue_entry, mechanism='queue_entry'),
    # En v4 (2026-09-29) chaque tuile Importer d'un port, et celle de l'onglet Lot, EST une zone
    # de dépôt rendue par la card commune : l'include l'atteste, comme pour `media_library_slot`.
    # Sans ce motif, une app SANS port de travail (composer) n'avait plus de `drop_zone_id` à
    # déclarer et passait rouge alors qu'elle a deux zones de dépôt.
    Criterion('drag_drop', 'F2', 'Zone drag & drop',
              lambda f: _present(f, TEMPLATES + JS,
                                 r'drop_zone_id|drop-zone|dragover|common/_new_item_card_v4\.html')),
    Criterion('url_ingest', 'F2', 'Import URL déclaratif (WAMA_INGEST + ensure_local_input)', _url_ingest,
              mechanism='source_ingest'),
    Criterion('batch_import', 'F2', 'Import batch unifié (batch-import.js + batch_parsers)', _batch_import,
              mechanism='batch'),
    # En v4 la tuile Médiathèque n'est plus déclarée (`show_media_library`) : chaque port fichier
    # la porte, filtrée par son type (`input_slots`). L'include de la v4 l'atteste donc.
    Criterion('media_library_slot', 'F2', 'Slot médiathèque sur la card d’entrée',
              lambda f: _present(f, TEMPLATES, r'show_media_library|common/_new_item_card_v4\.html')),
    Criterion('input_card_collapsed', 'F2', "Card d'entrée REPLIABLE (collapsible)",
              lambda f: _present(f, TEMPLATES, r'collapsible=True|collapsible=1'),
              mechanism='new_item_card'),
    # Grisage des MODÈLES par entrée : sans moteur IA il n'y a rien à griser (verdict
    # Fabien 13/08 — converter ffmpeg/pandoc → non applicable, même garde que F4) ; et sans
    # SÉLECTEUR il n'y a pas d'hôte (verdict Fabien 17/08 — describer routage auto,
    # avatarizer MuseTalk fixe → gate commun _has_engine_select, comme model_help).
    # Un APPEL de la brique hors commentaire (2026-10-13) — le NOM dans le texte brut comptait
    # les commentaires, comme le faux vert de `model_caps_ui` relevé le même jour. Ses deux
    # entrées (2026-11-09) : `init`, et `fromCardMatch` — l'appariement lu par le serveur.
    Criterion('input_match_ui', 'F2', 'Grisage des modèles incompatibles (WamaInputMatch)',
              lambda f: _present(f, TEMPLATES + JS, r'\bWamaInputMatch\s*\.\s*(?:init|fromCardMatch)\s*\(',
                                 code=True)
              if _uses_models(f) and _has_engine_select(f) else (None, None),
              mechanism='model_capabilities'),
    Criterion('filemanager_import', 'F2', 'Réception « Envoyer vers app » (wama:fileimported)',
              _filemanager_import),
    # Depuis 2026-08-13 la traversée vit dans la brique commune WamaFolderImport (extraite du
    # filemanager) : l'adoption se lit par `folder_input_id=` (card commune) ou l'appel direct.
    Criterion('recursive_import', 'F2', 'Import de DOSSIER récursif (brique WamaFolderImport)',
              _recursive_import,
              mechanism='folder_import'),
    # 2026-10-03 (ROUTE §11 #25) : le socle JS d'app, adopté 10/10 le jour où il a eu son
    # mécanisme — il en était resté à l'annexe d'`import_front`, à 0/10 dans le parc réel.
    Criterion('app_scripts_common', 'F3', "Socle JS d'app commun (_app_scripts.html)",
              _app_scripts_common, mechanism='app_scripts'),
    # Trou #26 (route §11) : le seul critère qui regarde si le markup d'entrée est ÉCOUTÉ.
    # Les autres critères d'import constatent une présence ; celui-ci constate un chargement.
    Criterion('import_wired', 'F2', 'Voie d’import CHARGÉE par le gabarit (dépôt non inerte)',
              _import_wired),
    # Jumeau d'ADOPTION (2026-09-07, 1ʳᵉ app en place sur la brique) : la voie d'import est la
    # brique commune WamaImport, pas une boucle upload maison. Jonction avec `import_front`.
    Criterion('import_front', 'F2', 'Voie d’import = brique commune WamaImport (front)',
              _import_front,
              mechanism='import_front'),
    # ── F3 UI / params / inspecteur ──
    Criterion('settings_modal_item', 'F3', 'Modale paramètres générée (WamaParams.render)', _params_modal,
              mechanism='param_schema'),
    # 2026-09-15 : le CONTENU de la modale est mesuré juste au-dessus ; son CYCLE ne l'était pas.
    Criterion('settings_modal_cycle', 'F3', 'Cycle de la modale par la brique (WamaParams.settingsModal)',
              _settings_modal_cycle, mechanism='param_schema'),
    # `init_from_schema` et `inspector_actions` RATTACHÉS à `inspector` le 2026-09-15 (ex-
    # `detail_registry`) : `initFromSchema` et `_inspector_actions.html` sont la brique
    # `wama-inspector.js` et son annexe — le registre de détail reste couvert par
    # `inspector_detail_wired` et `detail_spec`. Rattachés à côté, l'inspecteur figurait parmi les
    # mécanismes « sans critère » alors que trois critères le mesuraient.
    Criterion('init_from_schema', 'F3', 'Volet droit initFromSchema',
              lambda f: _present(f, TEMPLATES + JS, r'initFromSchema'),
              mechanism='inspector'),
    Criterion('inspector_adapters', 'F3', 'Adapters preview + detail (apps.py)', _inspector_adapters,
              mechanism='preview'),
    Criterion('inspector_actions', 'F3', 'Actions clonées dans le volet (_inspector_actions)',
              lambda f: _present(f, TEMPLATES, r"common/_inspector_actions\.html"),
              mechanism='inspector'),
    Criterion('settings_modal_footer', 'F3', 'Pied de modale commun (_settings_modal_footer)',
              lambda f: _present(f, TEMPLATES, r"common/_settings_modal_footer\.html"),
              mechanism='param_schema'),
    Criterion('model_help', 'F3', 'Descriptif moteur (wama-model-help)', _model_help,
              mechanism='model_capabilities'),
    Criterion('params_schema', 'F3', 'Schéma de paramètres déclaratif (params.py → PARAMS_JSON)',
              lambda f: _present(f, PARAMS, r'schema_to_dicts\(|derive_from_model\(|Param\('),
              mechanism='param_schema'),
    Criterion('params_modal_batch', 'F3', 'Modale BATCH générée par WamaParams', _params_modal_batch,
              mechanism='param_schema'),
    Criterion('card_chips', 'F3', 'Chips métadonnée sur la card (card_chips)',
              lambda f: _present(f, VIEWS + TEMPLATES, r'card_chips|_card_chips\.html'),
              mechanism='card_chips'),
    # ── Les 3 briques livrées le 18/08 et que RIEN ne mesurait (jonction 19/08) ──────────
    Criterion('card_gear', 'F3', 'data-* du gear ⚙ dérivés du schéma (brique card_gear)',
              _card_gear, mechanism='card_gear'),
    Criterion('card_preview_hydratee', 'F3',
              'Aperçu de résultat dans la card par le mécanisme commun (data-card-preview)',
              _card_preview_hydratee, mechanism='preview'),
    Criterion('inspector_detail_wired', 'F3',
              'Volet reflétant la card (data-preview-url + adapter detail enregistré)',
              _inspector_detail_wired, mechanism='detail_registry'),
    # show_if des capacités-MODÈLE : sans moteur IA il n'y a pas de capacités à dériver
    # (verdict Fabien 13/08 — même garde _uses_models que F4) ; sans SÉLECTEUR, pas d'hôte
    # (verdict Fabien 17/08 — gate commun _has_engine_select, comme model_help).
    Criterion('model_caps_ui', 'F3',
              'UI dérivée des capacités du modèle (cap_from au schéma, ou WamaModelCaps)',
              _model_caps_ui, mechanism='model_capabilities'),
    Criterion('modes', 'F3', 'Modes déclarés (APP_MODES) rendus par WamaModes', _modes_declared,
              mechanism='app_modes'),
    #: La FILE commune (`_queue.html`, 2026-10-20) porte le `card_layout` de son conteneur.
    Criterion('layout', 'F3', 'Bascule Ligne / Mosaïque (card_layout)',
              lambda f: _present(f, TEMPLATES + JS + VIEWS, r'card_layout|data-layout|common/_queue\.html'),
              mechanism='card_system'),
    Criterion('during_preview', 'F3', 'Aperçu « PENDANT » (émission backend + consommation front)',
              _during_preview,
              mechanism='preview'),
    Criterion('detail_spec', 'F3', 'Détail du volet en SPEC-donnée (register_app_detail_spec, A3a)',
              _detail_spec,
              mechanism='detail_registry'),
    # Plus de critère `result_tabs` (retiré le 2026-10-13 avec son mécanisme, REMOVAL_LEDGER
    # R127) : les lectures d'un résultat sont les faces de la visionneuse commune, et les deux
    # gestes qui menaient à une modale propre (bouton 👁 de card, double-clic intercepté) sont
    # tenus par `tests_preview_entry.CardPreviewsOpenTheCommonViewerTest`.
    # ── F4 modèles ──
    Criterion('eta_seeded', 'F4', 'ETA seedée auto-apprenante (record_run + estimate)', _eta_seeded,
              mechanism='eta'),
    Criterion('model_config', 'F4', 'Modèles déclarés par l’app (utils/model_config.py)',
              _f4(lambda f: _present(f, ['utils/model_config.py'], r'_MODELS\s*[:=]|_DIR\s*='))),
    Criterion('model_discovery', 'F4', 'Découverte au catalogue AIModel (_discover_<app>_models)',
              _f4(_model_discovery),
              mechanism='model_registry_discovery'),
    Criterion('backend_contract', 'F4', 'Backends dérivés de BaseModelBackend (contrat commun)',
              _f4(_backend_contract),
              mechanism='backend_contract'),
    Criterion('backend_packages', 'F4', 'Dépendances déclaratives (REQUIRED_PACKAGES)',
              _f4(_backend_packages)),
    Criterion('model_caps_canonical', 'F4', 'Entrée au catalogue en capacités CANONIQUES',
              _f4(_model_caps_canonical),
              mechanism='model_capabilities'),
    Criterion('select_model', 'F4', 'Sélection auto confiée à la brique commune (select_model)',
              _f4(_select_model),
              mechanism='model_selector'),
    # PAS enveloppé `_f4` : le curseur vaut aussi pour une app SANS modèle IA (converter décline
    # le curseur en réglages d'encodage) — l'enveloppe l'aurait rendue « non applicable » à tort
    # (mesuré le 20/09). La fonction rend elle-même None quand il n'y a rien à arbitrer.
    Criterion('quality_intent', 'F4',
              'Curseur rapide/qualité déclaré au schéma ET passé au tirage (intent_param)',
              _quality_intent,
              mechanism='auto_model'),
    Criterion('model_options_catalog', 'F4',
              'Options du select DÉRIVÉES du catalogue (jamais une liste en dur)',
              _f4(_model_options_from_catalog),
              mechanism='model_selector'),
    Criterion('vram_unloader', 'F4', 'Reclaim VRAM cross-app (unloader auto, explicite ou réservation)',
              _f4(_vram_unloader),
              mechanism='memory_manager'),
    Criterion('hf_cache_isolation', 'F4',
              'Modèle routé EXPLICITEMENT (cache_dir= / poids_locaux / poids de la route), env jamais muté',
              _f4(_hf_cache_routing),
              # Les LEVIERS du routage (`hf_weights`), pas la bascule de dernier recours (`hf_cache`,
              # sans emploi) à laquelle le critère était rattaché jusqu'au 2026-11-03.
              mechanism='hf_weights'),
    # ── F5 cycle de vie ──
    # ⚠ backend_routes et task_skeleton ne sont PAS enveloppés _f4 : la composition du corps
    # de tâche vaut pour toute app (le converter — sans modèle IA — est le pilote des deux).
    Criterion('backend_routes', 'F5', 'Routage vers le backend déclaré et lu (ROUTES par nature, ou catalogue par modèle)',
              _backend_routes,
              mechanism='codegen'),
    Criterion('task_skeleton', 'F5', "Tâche d'item par la brique commune (run_item_task, A2a)",
              _task_skeleton,
              mechanism='task_skeleton'),
    Criterion('anti_race', 'F5', 'Verrou anti-race sur TOUTES les vues de démarrage', _anti_race),
    # `reconcile_queue_of` : LA brique de la page d'index depuis le 2026-10-30 (les dix sources et
    # l'`IndexView` générée) — sans elle au motif, les dix apps passaient au rouge en l'adoptant.
    Criterion('reconcile_orphans', 'F5', 'Réconciliation RUNNING orphelins (IndexView)',
              lambda f: _present(f, VIEWS, r'reconcile_queue_of|reconcile_orphaned_running')),
    # L'APPEL de la brique, pas son nom (2026-11-02) : l'avatarizer et le converter étaient VERTS
    # avec une boucle écrite à la main, dans une fonction locale nommée `_auto_wrap_orphans`.
    Criterion('auto_wrap_orphans', 'F5', 'Auto-wrap des items hors batch',
              lambda f: _present(f, VIEWS, r'(?<![\w.])auto_wrap_orphans\(\s*user\b', code=True),
              mechanism='batch'),
    Criterion('processing_time', 'F5', 'ProcessingTimeMixin (temps réel persisté)',
              lambda f: _present(f, MODELS, r'ProcessingTimeMixin')),
    #: ⚠ DEUX graphies acceptées depuis le 2026-09-01 : les statuts ont pris un DOMICILE
    #: UNIQUE (`common/models.py::JOB_STATUS_CHOICES`, commit f192497a) et les apps
    #: l'IMPORTENT au lieu d'écrire 'SUCCESS' en dur. Ne chercher que la graphie en dur
    #: mettait les 10 apps au ROUGE le jour même de la centralisation — 3ᵉ occurrence du
    #: précédent `btn_order`/`batch_card_common` (le critère doit SUIVRE ce qu'il mesure
    #: quand ça se centralise, sinon il punit l'adoption).
    Criterion('status_vocab', 'F5', 'Vocabulaire de statuts SUCCESS/FAILURE en base',
              lambda f: _present(f, MODELS, r"'SUCCESS'|JOB_STATUS_CHOICES")),
    Criterion('cycle_button', 'F5', 'Bouton de cycle commun (_cycle_button)',
              lambda f: _present(f, TEMPLATES, r"common/_cycle_button\.html"),
              mechanism='cycle_button', covers=('start_btn',)),
    Criterion('card_html_endpoint', 'F5', 'Card = partial serveur + endpoint card_html',
              lambda f: _route_by_factory(f, r'card_html', 'make_card_view'),
              mechanism='card_system'),
    #: ⚠ DEUX graphies acceptees, et c'est deliberé : depuis le 2026-08-25 l'include de la card
    #: mere a migre dans `_queue_entry.html` (brique commune). Ne chercher que `_batch_card` dans
    #: le gabarit d'app ferait passer au ROUGE les 8 apps qui viennent de l'adopter — un critere
    #: qui mesure du markup doit SUIVRE ce markup quand il se centralise, sinon il punit
    #: l'adoption. Precedent identique : `btn_order`, rouge sur 10 apps quand le bouton
    #: telecharger a rejoint le partial commun (2026-08-23).
    #: Et une TROISIÈME depuis le 2026-10-20 : la FILE commune (`_queue.html`) inclut l'entrée.
    Criterion('batch_card_common', 'F5', 'Card mère de batch commune (_batch_card, direct ou via _queue_entry)',
              lambda f: _present(f, TEMPLATES, r"common/_(batch_card|queue_entry|queue)\.html"),
              mechanism='queue_front'),
    Criterion('queue_piece', 'F5', 'File commune d\'un seul tenant (_queue : barre, conteneur, entrées, état vide)',
              _queue_piece, mechanism='queue_front'),
    # L'APPEL (2026-11-02) : le converter était VERT en construisant sa file à la main, le nom
    # de la brique n'apparaissant que dans un commentaire et un import d'une voisine.
    Criterion('build_batches_list', 'F5', 'Agrégats de file communs (build_batches_list)',
              lambda f: _present(f, VIEWS, r'(?<![\w.])build_batches_list\(', code=True),
              mechanism='batch'),
    Criterion('queue_manipulation', 'F5', 'Manipulation directe (fabrique 4 vues)', _queue_manipulation,
              mechanism='queue_manipulation'),
    Criterion('queue_toolbar', 'F5', 'Tri/filtre communs (queue_view + _queue_toolbar)', _queue_toolbar,
              mechanism='queue_view'),
    Criterion('wama_card', 'F5', 'Contrat CSS .wama-card sur la card',
              lambda f: _present(f, CARD_TPL, r'wama-card'),
              mechanism='card_system'),
    # La card v3 (CARD_DESIGN §11, pilote reader) INTÈGRE état + barre (wama-status-dot +
    # wcv3-bar/wama-progress-track) : elle satisfait le critère SANS les includes v2 —
    # le check retardait sur le formalisme et sanctionnait les cards les plus récentes
    # (constaté 13/08 : reader/describer/composer rouges, puis converter au moment du port).
    Criterion('card_progress_brick', 'F5', 'État + progression par briques communes (v2 includes ou card v3)',
              lambda f: _present(f, TEMPLATES,
                                 r"common/_card_progress\.html|common/_card_state\.html"
                                 r"|wcv3-bar|wama-progress-track"),
              mechanism='progress_ui'),
    # `.wama-eta` posé par l'app, OU par le partial commun `_card_progress.html` (l. 36) — un
    # critère aveugle aux partials n'était vert, chez le transcriber, que par la balise
    # `wama-eta.js` (partie au socle le 2026-10-03).
    Criterion('eta_individual', 'F5', 'ETA affichée par card (.wama-eta)',
              lambda f: _present(f, TEMPLATES, r'wama-eta|common/_card_progress\.html'),
              mechanism='progress_ui'),
    # ETA de LOT : mesurée depuis le 2026-10-16 (le booléen déclaré était faux pour deux apps).
    Criterion('eta_batch', 'F5', 'ETA agrégée sur la card de lot (batch_info.eta_ids)',
              _eta_batch, mechanism='progress_ui'),
    Criterion('eta_queue', 'F5', 'Barre globale (_global_progress)',
              lambda f: _present(f, TEMPLATES, r"common/_global_progress\.html"),
              mechanism='progress_ui'),
    Criterion('toast', 'F5', 'WamaApp.toast (zéro alert())', _toast,
              mechanism='app_base_js'),
    Criterion('duplicate_wiring', 'F5', 'Duplication via la brique (handler UNIQUE)', _duplicate_wiring,
              mechanism='queue_duplication', covers=('duplicate_btn',)),
    # Jumeau du précédent, ajouté le 2026-08-22 EN MÊME TEMPS que la brique de suppression :
    # tant qu'aucun domicile commun n'existait, il n'y avait rien à mesurer (cf. `_delete_wiring`).
    Criterion('delete_wiring', 'F5', 'Suppression via la brique (handler UNIQUE)', _delete_wiring,
              mechanism='queue_front', covers=('delete_btn',)),
    # Troisième jumeau (2026-08-23) : la brique ⚙ a rejoint queue-actions.js. Les trois actions
    # de card qui SONT des comportements (dupliquer, supprimer, paramétrer) ont désormais chacune
    # leur critère — c'est la réponse à la « maille trop grossière » du §5 de WAMA_VERIFICATION :
    # on note des ACTIONS, pas un mécanisme fourre-tout qui passe au vert dès qu'un seul de ses
    # cinq comportements est vérifié.
    Criterion('settings_wiring', 'F5', 'Paramètres via la brique (bouton + ouvreur déclaré)',
              _settings_wiring, mechanism='queue_front', covers=('settings_btn',)),
    # 2026-09-24 — même geste, quatre noms de route : question de Fabien (« ne faut-il pas
    # uniformiser le nom des réglages ? »), la convention §3.1 existait déjà.
    Criterion('settings_route', 'F5', "Réglages d'un élément : route conventionnelle (settings/<int:pk>/, update_settings)",
              _settings_route, mechanism='queue_front'),
    # 2026-09-15 — ce que `delete_wiring` laissait passer (il atteste le BOUTON, pas la RÉPONSE)
    # et les briques de la suppression d'une card de lot sans rechargement de la page
    # (`ROUTE §10.2`). Ajoutés à la demande de Fabien : « s'il manque des critères dans la
    # grille il faut les rajouter ».
    Criterion('delete_batch_state', 'F5', "Suppression : la vue dit l'état du LOT (batch_state)",
              _delete_batch_state, mechanism='queue_entry'),
    Criterion('card_in_batch', 'F5', 'Card seule : position dans la file par la brique (is_batch_child)',
              _card_in_batch, mechanism='queue_entry'),
    Criterion('card_refresh_common', 'F5', 'Card redemandée au serveur par la brique (WamaApp.fetchCard)',
              _card_refresh_common, mechanism='app_base_js'),
    # 2026-09-22 : la brique de LECTURE d'un lot garantit l'ordre des lignes ; les 10 apps la
    # réécrivent à la main. Ajouté le jour où le générateur l'a adoptée (demande de Fabien :
    # la grille et les tests suivent le mécanisme, pas après coup).
    Criterion('batch_read_common', 'F5', "Éléments d'un lot lus par la brique (batch_elements, ordre des lignes)",
              _batch_read_common, mechanism='queue_entry'),
    # 2026-09-22 (suite) : la fabrique des six vues de lot existe (`make_batch_views`, extraite du
    # générateur) — une app qui la consomme n'écrit plus `def batch_start` & co. Vert dès que la
    # fabrique est appelée ; rouge tant que l'app définit ses vues de lot à la main.
    Criterion('batch_views_common', 'F5', 'Vues de lot par la fabrique commune (make_batch_views)',
              _batch_views_common, mechanism='batch_views'),
    # 2026-10-03 : la fabrique des vues de PROGRESSION (`make_progress_views`, ROUTE §11 #37) —
    # même forme que `batch_views_common`, écrit avec la brique (la grille suit le mécanisme).
    Criterion('progress_views_common', 'F5',
              'Vues de progression par la fabrique commune (make_progress_views)',
              _progress_views_common, mechanism='progress_views'),
    # 2026-10-04 : le ▶ d'un process, recopié dans six apps, extrait en fabrique — la grille
    # suit le mécanisme. Premier critère qui regarde le PIPELINE d'une app.
    Criterion('process_start_common', 'F5',
              "▶ d'un process par la fabrique commune (make_process_start_view)",
              _process_start_common, mechanism='process_start_view'),
    # 2026-10-29 : le ▶ d'une card et les ▶ / 🗑 de la file, extraits en fabrique (ROUTE §11 #39)
    # — la grille suit le mécanisme le jour où il naît.
    Criterion('item_views_common', 'F5',
              "▶ d'une card, ▶ et 🗑 de la file par la fabrique commune (make_item_views)",
              _item_views_common, mechanism='item_views'),
    # Les deux contrats COMMUNS du modèle de lot. `batch_semantics` porte `is_unitary`, que lisent
    # `_queue_entry.html` ET `is_batch_child` — son absence (jumelle `converter_01`, 15/09) rendait
    # tout lot en lot de plusieurs cards, sans erreur. `queue_order` : le mécanisme de même nom
    # n'avait AUCUN critère (`mechanisms_without_criterion`, relevé ce jour).
    Criterion('batch_semantics', 'F5', 'Modèle de lot : BatchMixin (is_unitary, fichier de lot)',
              lambda f: _present(f, MODELS, r'class\s+\w+\([^)]*\bBatchMixin\b'),
              mechanism='queue_entry'),
    Criterion('queue_order', 'F5', 'Modèle de lot : ordre manuel de la file (QueueOrderMixin)',
              lambda f: _present(f, MODELS, r'class\s+\w+\([^)]*\bQueueOrderMixin\b'),
              mechanism='queue_order'),
    # Quatrième jumeau (2026-08-23) : les QUATRE actions de card qui ont un domicile commun ont
    # chacune leur critère. ⬇ est rattaché à `param_schema` et non à `queue_front` : sa forme est
    # dictée par une DÉCLARATION du catalogue (`export_formats`/`export_binding`), pas par le
    # comportement de la file.
    Criterion('download_wiring', 'F3', 'Téléchargement via la brique (forme dérivée de la déclaration)',
              _download_wiring, mechanism='param_schema',
              covers=('download_btn', 'multi_format_download')),
    Criterion('output_naming', 'F3', 'Nom de sortie par la brique (process + modèle + id)',
              _output_naming, mechanism='output_naming'),
    # 2026-10-16 — deux booléens DÉCLARÉS passés à la mesure (`cross_app_options`, `save_profile`).
    Criterion('output_settings', 'F3', 'Réglages de sortie appliqués par le process « Sortie » commun',
              _output_settings, mechanism='output_process', covers=('cross_app_options',)),
    Criterion('settings_profiles', 'F3', 'Profils de réglages (sauver / réappliquer, optionnel)',
              _settings_profiles, covers=('save_profile',)),
    # 2026-10-17 — conventions que les dix apps tenaient sans qu'aucun critère ne les garde (la
    # liste des mécanismes de niveau app sans critère, une fois le balayage corrigé).
    Criterion('pipeline_declared', 'F5', 'Pipeline de process déclaré (register_app_pipeline)',
              _pipeline_declared, mechanism='process_pipeline'),
    Criterion('media_paths', 'F5', 'Champs fichier rangés par les assistants communs (media_paths)',
              _media_paths, mechanism='media_paths'),
    Criterion('static_versioning', 'F3', 'JS/CSS chargés par {% static_v %} (cache-busting)',
              _static_versioning, mechanism='static_versioning'),
    Criterion('fm_notify', 'F5', 'Gestionnaire de fichiers prévenu par les briques communes',
              _fm_notify, mechanism='fm_notify'),
    # 2026-11-01 : les autres gestes d'une card, extraits en fabrique (ROUTE §11 #42 ④) — la
    # grille suit le mécanisme le jour où il naît ; les deux critères de brique ci-dessous
    # reconnaissent la fabrique, qui appelle la brique pour l'app.
    Criterion('element_views_common', 'F5',
              "⏹ ⬇ 🗑 ⧉ ⚙ d'une card par la fabrique commune (make_item_views)",
              _element_views_common, mechanism='item_views'),
    Criterion('duplicate_instance', 'F5', 'duplicate_instance() (brique commune)',
              _duplicate_instance, mechanism='queue_duplication'),
    Criterion('release_card_file', 'F5', 'Retirer une card libère ses fichiers (release_card_files)',
              _release_card_file, mechanism='queue_duplication'),
    Criterion('user_settings', 'F5', 'Réglages user persistés (brique user_settings)', _user_settings,
              mechanism='user_settings'),
    # 2026-10-18 : `user_settings` ne mesurait que la PERSISTANCE — la naissance d'un élément par
    # la cascade commune n'était vérifiée nulle part, et deux apps sur dix la portaient.
    Criterion('birth_settings_common', 'F5',
              'Un élément naît par la cascade commune (user_settings.new_element_settings)',
              _birth_settings_common, mechanism='user_settings'),
    Criterion('start_all', 'F5', 'Vue start_all',
              lambda f: _present(f, URLS, r'start_all|start-all')),
    Criterion('clear_all', 'F5', 'Vue clear_all',
              lambda f: _present(f, URLS, r'clear_all|clear-all')),
    # `start_all` / `clear_all` / `download_all` ne lisent que la ROUTE ; celui-ci lit le CÂBLAGE
    # des trois boutons de la barre (2026-10-17).
    Criterion('queue_actions_common', 'F5', 'Barre de file (▶ ⬇ 🗑) câblée par les briques communes',
              _queue_actions_common, mechanism='queue_front'),
    Criterion('download_all', 'F5', 'Vue download_all : le ZIP de la file par la fabrique commune',
              _queue_zip_common, mechanism='progress_views'),
    Criterion('batch_template', 'F5', 'Gabarit batch téléchargeable',
              lambda f: _route_by_factory(f, r'batch_template|batch-template',
                                          'batch_template_response|settings_template_response')),
    Criterion('btn_order', 'F5', 'Ordre canonique des boutons ⚙▶⬇⧉🗑', _btn_order),
    Criterion('crash_redelivery_guard', 'F5', 'Garde anti-BOUCLE-de-crash (refuse_crash_redelivery)',
              # la brique task_skeleton (A2) porte la garde pour toute tâche qui l'adopte
              lambda f: _present(f, TASKS, r'refuse_crash_redelivery|run_item_task'),
              mechanism='process_control'),
    Criterion('error_message_field', 'F5', 'Champ error_message sur le modèle d’item',
              lambda f: _present(f, MODELS, r'error_message\s*=\s*models\.')),
    # ── F6 prompts & tool_api ──
    Criterion('prompt_targets', 'F6', 'Champs-prompt déclarés (PROMPT_TARGETS)',
              _f6_prompt(lambda f: (
                  f.app in _registry_keys('PROMPT_TARGETS', 'common/utils/app_metadata.py'),
                  f"common/utils/app_metadata.py PROMPT_TARGETS['{f.app}']"
                  if f.app in _registry_keys('PROMPT_TARGETS', 'common/utils/app_metadata.py')
                  else "champ prompt non déclaré → ni traduction ni enrichissement")),
              mechanism='prompt_pipeline'),
    Criterion('prompt_pipeline', 'F6', 'Pipeline commune appelée (process_prompt_for)',
              _f6_prompt(lambda f: _present(f, TASKS + VIEWS, r'process_prompt_for')),
              mechanism='prompt_pipeline'),
    Criterion('prompt_skill', 'F6', 'Skill de prompt dédiée (common/prompt_skills/<app>-*.md)',
              _f6_prompt(_prompt_skill)),
    Criterion('prompt_enrich_ui', 'F6', 'Champ prompt à deux états (wama-prompt-enrich)',
              _f6_prompt(lambda f: _present(f, TEMPLATES + JS, r'wama-prompt-enrich|WamaPromptEnrich')),
              mechanism='prompt_pipeline'),
    Criterion('triad_specs', 'F6', 'Triade construite de la déclaration (TRIAD_SPECS, A4)',
              _triad_specs,
              mechanism='tool_api'),
    Criterion('tool_api_item_id', 'F6', "Contrat de retour add_to_<app> → 'item_id'", _tool_api_item_id,
              mechanism='tool_api'),
    Criterion('tool_routes', 'F6', "Routes d'action de l'app : chacune a son outil d'assistant",
              _tool_routes, mechanism='tool_api'),
    # ── F7 permissions & scope données ──
    Criterion('access_policy', 'F7', "Gating d'app déclaré (DEFAULT_APP_ACCESS)", _access_policy),
    Criterion('access_guard_routes', 'F7',
              "Toutes les routes de l'app jugées par la garde d'accès (AppAccessMiddleware)",
              _access_guard_routes),
    Criterion('user_scope', 'F7', 'Requêtes filtrées par utilisateur (scope données)',
              _user_scope, mechanism='scoping'),
    Criterion('shareable_models', 'F7', 'Cards ET batchs partageables (ScopedVisibility)',
              _shareable_models,
              mechanism='scoped_visibility'),
    Criterion('scoped_reads', 'F7', 'Lectures via les accès nommés (visible_or_404/visible_to)',
              _scoped_reads,
              mechanism='scoping'),
    # ── F8 studio ──
    Criterion('studio_runnable', 'F8', 'Nœud studio câblé (GENERIC_APPS)',
              _studio_runnable,
              mechanism='generic_runner'),
    Criterion('studio_params_module', 'F8', 'Params du nœud tirés du schéma de l’app', _studio_params,
              mechanism='param_schema'),
]


def run_checks(app_ids: list[str]) -> dict:
    """Exécute tous les critères sur chaque app. Retourne le rapport sérialisable."""
    # `mechanism` (2026-10-16) : la page `/apps/` en déduit les clés DÉCLARÉES que des critères
    # mesurés couvrent déjà (`app_registry._measured_conformity`).
    report = {'criteria': {c.key: {'facette': c.facette, 'label': c.label,
                                   'mechanism': getattr(c, 'mechanism', None),
                                   'covers': list(getattr(c, 'covers', ()) or ())}
                           for c in CRITERIA},
              'apps': {}}
    for app in app_ids:
        f = _AppFiles(app)
        conv, evidence = {}, {}
        for c in CRITERIA:
            try:
                state, ev = c.fn(f)
            except Exception as exc:  # un check cassé ne doit pas invalider le rapport
                state, ev = None, f'CHECK ERROR: {exc}'
            if state is not None:
                conv[c.key] = state
            if ev:
                evidence[c.key] = ev
        ok = sum(1 for v in conv.values() if v is True)
        partial = sum(1 for v in conv.values() if v == 'partial')
        total = len(conv)
        report['apps'][app] = {
            'conv': conv, 'evidence': evidence,
            'score': ok, 'partial': partial, 'total': total,
            'pct': int((ok + 0.5 * partial) / total * 100) if total else 100,
        }
    return report
