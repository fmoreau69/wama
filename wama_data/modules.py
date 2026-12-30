"""
Registre DÉCLARATIF des modules de WAMA Data — et la MESURE de leur avancement.

POURQUOI CE FICHIER EXISTE (2026-08-22, recadrage Fabien)
    J'ai proposé un plan d'implémentation sans inventaire de l'existant : j'ai voulu « décider la
    forme » du manifeste `dataset` qui existe déjà, découvert `functions/io/rtmaps_rec.py` par
    hasard, et proposé de construire un Segmenter dont l'équivalent est écrit depuis des années
    ailleurs. La cause n'est pas l'inattention : c'est qu'**il n'existait aucun état lisible**.

    `PROJECT_STATUS §39` en est la démonstration. Écrit le 2026-07-22, il annonce « 10 DataType »
    et « 19 fonctions au catalogue ». Le réel : 11 et 31, plus deux briques entières qu'il ignore.
    Personne ne l'a mis à jour — un état écrit à la main DÉRIVE, toujours. Ajouter un quatrième
    `.md` de statut aurait reproduit exactement le même défaut.

    D'où le choix : **on ne déclare pas l'avancement, on le MESURE**. Ce registre déclare seulement
    ce qu'un module EST CENSÉ contenir ; l'état est calculé depuis le code réel et rendu dans
    `WAMA_DATA_WORLD.md §0` par `doc_facts`. Même geste que `mecanismes.py` → `WAMA_MECANISMES.md` :
    la source est le code, le document n'est qu'un rendu, donc incapable de mentir.

CE QU'ON DÉCLARE ICI
    L'INTENTION d'un module : ce qu'il fait, quelles briques il doit posséder, quelles fonctions il
    doit exposer au catalogue. Jamais son état — c'est précisément ce qu'on refuse d'écrire.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple


@dataclass(frozen=True)
class ModuleData:
    """Un module du monde DATA : ce qu'il fait, et ce qu'il DEVRA contenir."""

    key: str
    name: str
    #: Une ligne. Ce que le module fait, pas comment.
    role: str
    #: Ce qu'il consomme → ce qu'il produit, en vocabulaire de `data_types`.
    stream: str
    #: Briques attendues (chemins relatifs à BASE_DIR). Vide = rien n'est encore spécifié.
    briques: Tuple[str, ...] = ()
    #: Clés attendues au `FUNCTION_CATALOG`.
    fonctions: Tuple[str, ...] = ()
    #: Section de `WAMA_DATA_WORLD.md` portant l'intention.
    doc: str = ''
    #: Ce qui bloque, en une ligne. Rendu tel quel — un blocage tu se paie plus tard.
    bloque_par: str = ''


#: ⚠ ORDRE = celui de la chaîne d'exploitation, pas l'ordre alphabétique : c'est ainsi qu'on lit
#: un avancement (où s'arrête-t-on ?), et le rendu le conserve.
MODULES: Tuple[ModuleData, ...] = (
    ModuleData(
        'importer', 'Importer', "Lit une source et rend un référentiel temporel interrogeable",
        "fichiers + manifeste `dataset` → référentiel, écrit en `.wdat`",
        briques=('wama_data/sources/__init__.py',
                 'wama_data/sources/_sqlite.py',
                 'wama_data/sources/trip.py',
                 'wama_data/sources/wdat.py',
                 'wama_data/sources/tabular.py',
                 'wama_data/sources/rtmaps.py',
                 'wama_data/containers/__init__.py',
                 'wama_data/containers/wdat.py',
                 'wama_data/containers/trip.py'),
        doc='§6.6, §6.6bis, §9bis.1, §9quater.2, §9duodecies, §9terdecies',
        bloque_par="⚠ L'alignement par TRIGGERS (D12) est au catalogue "
                   "(`pulse_alignment` le 2026-12-06, `pulse_retime` le 2026-12-25) — reste à recaler toute une base d'un "
                   "geste ; ⚠ le lecteur `.rec` EXISTE depuis le "
                   "2026-08-24 (`sources/rtmaps.py`, inventaire par le `.idy`, vérifié sur les DEUX "
                   "grammaires RTMaps et contre l'export CSV de RTMaps lui-même) — reste la couche "
                   "SÉMANTIQUE par famille de flux (le `data_parser/` de pynd : `clé=valeur` à "
                   "virgule française, JSON, colonnes tabulées), la charge étant aujourd'hui rendue "
                   "telle quelle ; `functions/io/rtmaps_rec.py` demeure un utilitaire du Lab, non "
                   "migré à dessein. ⚠ « l'ÉCRITURE du conteneur natif `.wdat` reste à écrire — "
                   "aucune ligne n'écrit encore de SQLite » a été RETIRÉ le 2026-08-24 : "
                   "l'écrivain (`containers/`, un moteur et deux schémas) ET le lecteur "
                   "(`sources/wdat.py`) sont livrés, l'aller-retour est éprouvé et la "
                   "compatibilité BIND attestée par contre-épreuve (§9duodecies, §9terdecies). "
                   "⚠ « `DATASET_SOURCES` non réconcilié avec le registre des lecteurs (G1) » a "
                   "été RETIRÉ de cette liste le 2026-08-24 : c'était une glose fausse à deux "
                   "titres (§9decies). G1 dit « le moteur ne cite aucun format » — vrai défaut, "
                   "corrigé, testé. Et `source.type` (PROVENANCE) n'a pas à coïncider avec un "
                   "format de lecteur (CAPACITÉ) : le kind réclame un reader source-AGNOSTIQUE",
    ),
    ModuleData(
        'referentiel', 'Référentiel temporel', "Aligne des flux à cadences incommensurables",
        "référentiel → échantillons, `segments`, vue décimée, cadres typés",
        briques=('wama_data/core/temporal.py',
                 'wama_data/frames.py'),
        doc='§2, §3, §9quater.7',
        bloque_par="⚠ Son blocage « AUCUN consommateur » est LEVÉ le 2026-08-23 : il n'en avait "
                   "aucun parce que rien ne pouvait convertir sa sortie en `TypedFrame` — c'est "
                   "désormais `frames.py`. Un flux chargé traverse une fonction du catalogue et "
                   "revient au référentiel (34 tests). La fenêtre et la résolution sont une "
                   "DÉCLARATION sérialisable depuis le 2026-08-23 (`wama_data/view.py`)",
    ),
    ModuleData(
        'connector', 'Connector', "Branche une base existante comme source",
        "base SQLite (`.trip` externe, `.wdat` natif) → référentiel",
        briques=('wama_data/sources/_sqlite.py',
                 'wama_data/sources/trip.py',
                 'wama_data/sources/wdat.py',
                 'wama_data/functions/io/connector.py'),
        doc='§6.2, §9quater.2, §9terdecies',
        bloque_par="Les DEUX bases se lisent depuis le 2026-08-24 (`.trip` externe et `.wdat` "
                   "natif, socle SQLite partagé). Ce qui le sépare de l'Importer n'est PAS une "
                   "capacité de lecture mais un GESTE, et il est DÉCIDÉ (Fabien, "
                   "§7 et §11.5) : l'Importer rassemble des fichiers volants dans un nouveau "
                   "`.wdat`, le Connector connecte une base déjà constituée (`.wdat`, `.trip`…) "
                   "sans la copier. ~~« décision ouverte 5 »~~ corrigé le 2026-10-11 : une base "
                   "connectée qui change relève de `STALE` ; reste à lui donner une EMPREINTE — la "
                   "photo des entrées surveillées ne garde que leur chemin "
                   "(`WAMA_APP_GENERATION_ROUTE §10.6` point 9, n°5). ✅ 2026-10-11 : le GESTE "
                   "existe — entrée `data_connector` du kind `pipeline` (`functions/io/connector.py` : "
                   "une base ou un dossier de bases, inventaire seul, flux lus à la demande), "
                   "consommée par la sortie `data_export` ; reste le choix d'un flux pour une "
                   "fonction (card du Data Analyzer)",
    ),
    ModuleData(
        'explorer', 'Explorer', "Explore un dataset en table et en graphe — c'est aussi "
                                "l'INTERFACE du Calculator : la vue tableur est le lieu où l'on "
                                "ajoute une colonne calculée et où l'on voit le résultat",
        "référentiel → vues table/graphe + colonnes calculées",
        briques=('wama_data/frames.py',
                 'wama_data/view.py',
                 'wama_data/sources/_window.py'),
        doc='§7, §9quater.6, §9quater.7',
        bloque_par="CŒUR LIVRÉ le 2026-08-23 — le PONT (`frames.py`) et le VIEW-MODEL (`view.py`) : une "
                   "`View` déclare flux/fenêtre/résolution/colonnes dérivées, est sérialisable en JSON, et rend la règle de §9quater.4 EXÉCUTABLE "
                   "en la dérivant de la `FunctionCategory`. Le GRAPHE est livré le 2026-12-25 : la fenêtre "
                   "d'un ou plusieurs flux, servie par `/data/window/` et dessinée par la brique "
                   "`timeseries_chart` (uPlot). Reste la PAGE qui les porte (le Data Analyzer) et la "
                   "vue en table",
    ),
    ModuleData(
        'segmenter', 'Segmenter', "Produit des segments : autour d'un événement, par jonction de "
                                  "deux flux, par CHAÎNE de conditions (ET/OU/XOR/NON) avec "
                                  "hystérésis, par plages constantes d'un catégoriel, ou par "
                                  "CODAGE (humain ou IA) — la chaîne sort en segments OU en "
                                  "événements, au choix du PORT",
        "`events` ou signal + conditions → `segments` | `events`",
        briques=('wama_data/core/segmentation.py',
                 'wama_data/core/conditions.py',
                 'wama_data/core/coding.py',
                 'wama_data/functions/temporal/segmentation.py',
                 'wama_data/functions/temporal/conditions.py',
                 'wama_data/functions/temporal/coding.py'),
        fonctions=('segment_around_events', 'segment_join', 'segment_conditional',
                   'segment_condition_chain', 'event_condition_chain',
                   'segment_states', 'segment_within',
                   'coding_segments', 'coding_events', 'coding_agreement'),
        doc='§9ter (spécification), §9ter.6 A-B (portage), §6.7',
        bloque_par="MOTEUR complet — le portage schéma-driven de §9ter.6 A-B est LIVRÉ le "
                   "2026-08-23 (chaîne de conditions en ARBRE, 14 opérateurs filtrés par la SORTE "
                   "de colonne LUE dans la donnée, offsets et « répéter » de la jonction, second "
                   "port `masque → events`). Restent DEUX manques de §9ter.6 A, tous deux "
                   "d'INTERFACE et non de moteur : le filtrage manuel occurrence par occurrence "
                   "(= la file de cards + l'inspecteur, mécanisme existant, zéro code) et "
                   "l'interface de codage, qui doit se GÉNÉRER du protocole — elle dépend du "
                   "transport (Magneto + vue média) et de la vue déclarative, donc du Visualizer",
    ),
    ModuleData(
        'calculator', 'Calculator',
        # ⚠ La déclaration ne portait QUE le second mode. Précision de Fabien (2026-08-22) :
        # le Calculator en a DEUX, et le premier n'est pas un cas particulier du second — il ne
        # change pas la granularité (une ligne par échantillon reste une ligne par échantillon),
        # là où l'agrégation par segment la change. D'où deux catégories de catalogue distinctes,
        # `enricher` et `aggregate`, et non une famille unique.
        "Calcule des COLONNES DÉRIVÉES (moyenne glissante, dérivée, cumul) et des INDICATEURS "
        "PAR SEGMENT qu'il adjoint aux segments",
        "signal → signal enrichi · `segments` + signal → colonnes d'indicateurs",
        briques=('wama_data/core/calculation.py',
                 'wama_data/core/values.py',
                 'wama_data/functions/temporal/calculation.py'),
        fonctions=('calc_rolling', 'calc_derivative', 'calc_cumulative', 'calc_per_segment'),
        doc='§6.7',
        bloque_par="MOTEUR écrit et éprouvé (49 tests — 32 sur le cœur pur, 17 sur la frontière "
                   "pandas) : reste son emploi sur un corpus RÉEL, qui dépend de l'Importer — "
                   "sans flux aligné, il n'y a rien à calculer",
    ),
    ModuleData(
        'visualizer', 'Visualizer', "Vues synchronisées sur l'axe partagé (plugins)",
        "référentiel → plugins co-chargés",
        doc='§4, §8.2',
        bloque_par="vue déclarative = verrou §7ter point 3 ; écrire 2-3 plugins AVANT d'extraire",
    ),
    ModuleData(
        'exporter', 'Exporter',
        # ⚠ « pivot long → large » a été RETIRÉ le 2026-08-23 : c'était faux (§6.7, corrigé).
        # Une table de situations est déjà `occurrences × indicateurs` ; l'export n'oriente rien,
        # il SÉLECTIONNE des colonnes, les ordonne, et concatène. Le portage schéma-driven est
        # spécifié en §9ter.6 — une DÉCLARATION d'export (donc un manifeste), deux axes de
        # regroupement au lieu de quatre branches, et l'interface générée du schéma.
        # ⚠ 2ᵉ recadrage de Fabien le 2026-08-23 : l'Exporter n'est en aval d'AUCUN module. Il
        # exporte TOUT le contenu d'un trip — données, méta-infos, événements, situations (avec
        # les indicateurs qui y ont été adjoints) — de façon entièrement configurable. J'avais
        # écrit qu'il dépendait de la chaîne conditionnelle du Segmenter : faux deux fois, car
        # celle-ci n'est qu'un mode de segmentation parmi plusieurs, et l'export n'en dépend pas.
        "Exporte TOUT le contenu d'un trip de façon configurable — données, méta-infos, "
        "événements, situations et leurs indicateurs : sélection ordonnée de colonnes, identité, "
        "contexte, regroupement",
        "données/méta/`events`/`segments` + sélection → fichiers (concaténation, jamais pivot)",
        briques=('wama_data/core/export.py',
                 'wama_data/functions/io/export.py'),
        doc='§9ter.5, §9ter.6 C',
        bloque_par="MOTEUR écrit et éprouvé le 2026-08-23 (49 tests — 37 sur le cœur pur, 12 sur "
                   "la frontière pandas) sur le modèle RÉEL cette fois : une DÉCLARATION "
                   "sérialisable, DEUX axes de regroupement au lieu des quatre branches "
                   "recopiées, l'aperçu qui EST l'export borné. ⚠ Il n'est PAS au catalogue de "
                   "fonctions et ce n'est pas un oubli : un puits n'a pas de `FunctionCategory` "
                   "honnête. ⚠ MAIS SON BLOCAGE A CHANGÉ DE NATURE le 2026-08-24 : **D13 est "
                   "TRANCHÉE** (§9undecies.2 — un seul kind `pipeline`, étendu d'un nœud "
                   "`function`). Ce n'est donc plus une décision qu'on attend, c'est une "
                   "IMPLÉMENTATION qui manque, et l'abstention de `functions/io/export.py` — "
                   "écrite « tant que D13 n'est pas tranchée » — doit être relue à cette lumière. "
                   "Le nœud `function` du kind est CODÉ depuis le 2026-09-09 (corrigé le "
                   "2026-09-15). Forme PRÉCISÉE par Fabien le 2026-09-15 (§11.8 ⑨ ; ~~« décision "
                   "ouverte 6 »~~ corrigé le 2026-10-11) : l'export est un NŒUD DE SORTIE qui "
                   "porte sa `Declaration` — N exports (tables, événements, situations) = N "
                   "nœuds de sortie — et un pipeline SANS process (entrée → sortie) doit être "
                   "accepté. ✅ LIVRÉ le 2026-10-11 : nœud de sortie `data_export` "
                   "(`functions/io/export.export_lots`), pipeline sans process accepté par "
                   "`studio/services/launch.py` (`WAMA_APP_GENERATION_ROUTE §10.6` point 3.6). "
                   "Restent : l'ÉDITEUR des déclarations (famille → tables → colonnes ordonnées → "
                   "aperçu, §11.1 — saisie JSON en attendant), "
                   "les formats `xlsx`/`mat` (refusés explicitement, pas écrits), et l'app qui le "
                   "pilote (l'Analyzer)",
    ),
    ModuleData(
        'recorder', 'Recorder', "Enregistre plusieurs sources à la fois, média et données",
        "caméras, micros, écran, flux LSL/RTMaps/ROS → une card, une piste par source",
        doc='§7',
        bloque_par="née au bac à sable le 2026-12-28, monde Transversal (D5 : UNE app média et "
                   "données, `ROADMAP §32.8`) : caméras, écran, micros, et depuis le 2026-12-29 les "
                   "données d'un poste (`relay.py`, LSL et RTMaps ; ROS reste à écrire). À juger puis "
                   "promouvoir ; jamais essayé avec un vrai poste d'acquisition",
    ),
    ModuleData(
        # ⚠ Précisé le 2026-09-15 (Fabien) : l'Analyzer n'est PAS le moteur d'exécution — c'est
        # l'APP-FILE du monde Data (WAMA_DATA_WORLD §11.8), qui entre dans APP_CATALOG sous le
        # monde `data`. L'exécution est celle du moteur COMMUN (WAMA_APP_GENERATION_ROUTE §10.6).
        'analyzer', 'Analyzer', "L'app-file du monde Data : ses cards (unitaires ou lots) portent "
                                "chacune un pipeline — entrées, process, sorties",
        "card (source + manifeste `pipeline`, vide ou composé) → process exécutés par le moteur commun",
        doc='§11.8, §9bis.2',
        bloque_par="D13 TRANCHÉE le 2026-08-24 (§9undecies.2) et CODÉE le 2026-09-09 : le kind "
                   "`pipeline` accepte le nœud `function`, l'exécuteur du Studio "
                   "(`studio/tasks.py`) dispatche sur le kind — app = job de file asynchrone, "
                   "fonction pure = transformation typée synchrone, fonction app-bound = `impl` "
                   "pollée — et le registre `cam_analyzer.PASSES` s'exporte en manifeste "
                   "`pipeline` (`manifests/pipelines/`). Depuis, le moteur commun est LIVRÉ "
                   "(P3, P5, P6 : `ProcessRun`, états communs dont `STALE`, bande des process de "
                   "la card, promotion fille ↔ mère, dix apps Médias dessus). Ce qui manque à "
                   "l'Analyzer (relevé le 2026-10-11) : l'APP-FILE elle-même (entrée au catalogue "
                   "sous le monde `data`, décidée le 2026-09-15) ; les réglages d'un nœud "
                   "`ParamSpec` rendus dans l'Analyzer lui-même (le Studio les rend déjà par "
                   "`WamaParams`, depuis `f1c3d4e1`, marche R1 — route tous mondes : "
                   "`WAMA_APP_GENERATION_ROUTE §10.6` 3.3bis, marche P7a) ; ~~un pipeline porté PAR "
                   "LA CARD~~ (✅ moteur le 2026-11-11, `ROUTE §10.6` 3.2bis marches 2-3 : la card "
                   "porte ce qu'elle ajoute, méta-process compris, joué par la glu commune dans son "
                   "`.wdat` de travail — reste le GESTE à l'écran, marche 5) ; ~~l'export en nœuds de sortie et le pipeline sans process~~ "
                   "(✅ 2026-10-11) ; l'empreinte des entrées connectées ; la porte d'ingestion d'un manifeste de "
                   "pipeline (marche E) — séquence : `WAMA_APP_GENERATION_ROUTE §10.6` marche P7",
    ),
)


# ──────────────────────────────────────────────────────────────────────────────────────────────
# MESURE — rien ici ne déclare un état ; tout est lu dans le code
# ──────────────────────────────────────────────────────────────────────────────────────────────

def _racine() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR)


def _catalogue() -> set:
    try:
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG
        return set(FUNCTION_CATALOG)
    except Exception:
        return set()


def _consommateurs(brique: str) -> Tuple[int, int]:
    """(consommateurs INTERNES à WAMA Data, consommateurs EXTERNES), hors tests et registres.

    ⚠ La distinction est le cœur de la mesure. Un module consommé uniquement PAR WAMA DATA
    lui-même reste inerte du point de vue du produit : le sous-système peut être parfaitement
    cohérent et ne servir à personne. C'est exactement l'état du référentiel temporel — utilisé
    par les lecteurs de sources, donc « consommé », mais aucune app, aucune tâche, aucun endpoint
    ne s'en sert. Ne compter qu'un total aurait affiché ✅ sur un sous-système sans usage.
    """
    import subprocess
    feuille = Path(brique).stem
    if feuille == '__init__':
        feuille = Path(brique).parent.name
    try:
        out = subprocess.run(
            ['git', 'grep', '-l', '-E', rf'from\s+\.{{0,3}}{feuille}\s+import|import\s+{feuille}\b',
             '--', '*.py'],
            cwd=str(_racine()), capture_output=True, text=True, timeout=30).stdout
    except Exception:
        return 0, 0
    interne = externe = 0
    for f in out.splitlines():
        f = f.strip()
        if not f or f == brique:
            continue
        name = Path(f).name
        if 'test' in name or name in ('mecanismes.py', 'modules.py'):
            continue
        if f.startswith('wama_data/'):
            interne += 1
        else:
            externe += 1
    return interne, externe


def measure() -> List[dict]:
    """État RÉEL de chaque module, calculé depuis le code. Aucune valeur écrite à la main."""
    racine, catalogue = _racine(), _catalogue()
    out: List[dict] = []
    for m in MODULES:
        present = [b for b in m.briques if (racine / b).exists()]
        fonctions = [f for f in m.fonctions if f in catalogue]
        paires = [_consommateurs(b) for b in present]
        interne = sum(p[0] for p in paires)
        externe = sum(p[1] for p in paires)

        # Un test « couvre » une brique s'il en porte le nom (convention du dépôt : `tests_<sujet>`).
        # ⚠ On construit les chemins CANDIDATS au lieu de balayer l'arborescence : un
        # `racine.glob('**/tests_*.py')` traverse `venv_linux`, `venv_win` et `AI-models` — mesuré,
        # la commande ne rendait plus la main. Même classe de défaut que l'agrégation par OFFSET
        # corrigée le 21/08 : une opération qui paraît anodine et qui parcourt tout.
        testees = []
        for b in present:
            path = racine / b
            sujet = path.stem if path.stem != '__init__' else path.parent.name
            dossiers = {path.parent, path.parent.parent}
            if any((d / f'{prefixe}_{sujet}.py').exists()
                   for d in dossiers for prefixe in ('tests', 'test')):
                testees.append(b)

        if not m.briques:
            etat = '⏳'          # rien de spécifié : le module n'est pas commencé
        elif len(present) < len(m.briques):
            etat = '🔄'
        elif not externe:
            # Livré, éventuellement consommé DANS WAMA Data, mais personne au-dehors ne s'en
            # sert : le sous-système est cohérent et sans usage. C'est un état à part entière.
            etat = '🔶'
        else:
            etat = '✅'
        out.append({
            'key': m.key, 'name': m.name, 'role': m.role, 'stream': m.stream, 'doc': m.doc,
            'etat': etat, 'briques': (len(present), len(m.briques)),
            'testees': len(testees), 'fonctions': (len(fonctions), len(m.fonctions)),
            'interne': interne, 'externe': externe, 'bloque_par': m.bloque_par,
        })
    return out
