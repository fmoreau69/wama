"""
Sélection intelligente de modèles — centralisée pour toutes les apps WAMA.

S'appuie sur le catalogue `AIModel` (source de vérité : téléchargé ? chargé ? VRAM,
capacités via `capabilities` — canonique ; `extra_info` = opérationnel/transition) et la
VRAM libre de la carte (`get_free_vram_gb`, par le gouverneur). Unifie les logiques
jusque-là dupliquées par app (anonymizer `ModelSelector`, transcriber `manager`, et le
`backend_selector` VRAM-aware qui était planifié).

Principe : model_manager = cerveau + source de vérité ; les apps appellent ce service
(ou en font de fins adaptateurs). Voir `memory/project_model_manager_centralization.md`.
"""

import logging
import math
from typing import List, NamedTuple, Optional

logger = logging.getLogger(__name__)


def get_free_vram_gb() -> Optional[float]:
    """VRAM libre (Go) du GPU le plus libre, MOINS ce que d'autres process ont réservé.

    ⚠⚠ LA DÉDUCTION A ÉTÉ AJOUTÉE LE 2026-09-08 (revérification demandée par Fabien : « ce n'est
    pas géré par le model manager et le gouverneur ? »). Elle l'était à MOITIÉ, et c'est pire
    qu'un manque franc : la sélection auto ÉTAIT VRAM-aware — `budget = get_free_vram_gb()`, et
    `_best_by_vram` écarte ce qui n'entre pas — mais elle lisait la mesure NAÏVE du pilote. Or le
    gouverneur porte déjà la bonne (`effective_free_gb`), dont la docstring dit exactement ce qui
    manquait : « `mem_get_info()` ne voit que le présent et ignore qu'un autre process s'apprête
    à prendre 18 Go ». Deux tâches lancées de front voyaient donc toutes deux le GPU libre, et
    passaient — c'est le scénario de superposition que le gouverneur existe pour empêcher.

    On ne remplace PAS l'appel par `effective_free_gb()` : celle-ci rend `0.0` faute de carte, ce
    qui vaudrait « aucun budget » et écarterait TOUS les modèles. Ici, `None` veut dire « budget
    inconnu, ne contraint pas ». La mesure, elle, est la même (`card_free_gb`).

    ⚠ Depuis le 2026-11-04 la sonde est la CARTE. C'était celle du moniteur (total − alloué de CE
    process) : aveugle à tout occupant sans ligne au registre, et mesuré ce jour-là, le budget
    restait à 20,84 Go quand la carte n'en avait que 12,90 — le tirage retenait un modèle que la
    garde faisait ensuite attendre. Elle ouvrait aussi un contexte CUDA dans le process web.
    """
    try:
        from wama.common.services.resource_governor import card_free_gb, unseen_reserved_gb
    except Exception as e:
        logger.debug(f"[model_selector] gouverneur indisponible : {e}")
        return None
    libre = card_free_gb()
    if libre is None:
        return None
    try:
        reserve = unseen_reserved_gb('card')
    except Exception as e:      # registre indisponible : on ne DÉGRADE pas, on rend le brut
        logger.debug(f"[model_selector] registre de réservations indisponible : {e}")
        return libre
    if reserve:
        logger.info(f"[model_selector] budget VRAM : {libre:.1f} Go libres − {reserve:.1f} Go "
                    f"annoncés sans être encore pris = {max(0.0, libre - reserve):.1f} Go")
    return max(0.0, libre - reserve)


def _supports(model, requires, classes) -> bool:
    """Filtre capacités via `capabilities` (source canonique) — `requires` = clés truthy ;
    `classes` ⊆ capabilities['classes'].

    Réconciliation C1 (REMOVAL_LEDGER F3) : `capabilities` est LA source (lue aussi par WamaModelCaps,
    lang_routing, get_registry_models). `extra_info` = repli de TRANSITION (ancien emplacement, +
    l'alias historique `class_list` des modèles YOLO) tant que la découverte n'a pas tout basculé.
    """
    caps = model.capabilities or {}
    ei = model.extra_info or {}
    if requires and not all(caps.get(k) or ei.get(k) for k in requires):
        return False
    if classes:
        supported = set(caps.get('classes') or ei.get('classes') or ei.get('class_list') or [])
        if not set(classes).issubset(supported):
            return False
    return True


def _rank_key(pool, family=None):
    """
    Fabrique la clé de tri « (déjà chargé, qualité) » pour CE lot de candidats.

    ⚠ POURQUOI LA CLÉ DÉPEND DU LOT. L'ancienne version faisait
    `quality_index if not None else vram_gb`, c'est-à-dire qu'elle comparait **deux échelles
    incommensurables** : l'indice va de −26,7 (embeddings) à 58,7 (qwen3.6:35b), la VRAM de 0,1
    à 24 Go. Un modèle porteur d'un indice battait donc mécaniquement tout modèle qui n'en avait
    pas, quel que soit son mérite — et poser un premier indice mesuré sur un YOLO aurait suffi à
    fausser toute la sélection vision (constaté le 2026-08-12 en préparant la boucle qualité).

    Règle : on ne mélange JAMAIS deux échelles, et `NULL` reste « inconnu », pas « mauvais ».

    Étage BENCHMARK (2026-08-19, échelle des signaux : a priori < benchmark tiers < mesure
    interne) : le sous-indice de domaine, sinon le `benchmark_index` tiers COMPARABLE
    (Artificial Analysis, `sync_benchmarks`), sinon l'a priori, sinon la VRAM.

    ⚠ CE PARAGRAPHE DISAIT « si TOUT le lot le porte … sinon on retombe pour TOUT LE MONDE »
    jusqu'au 2026-09-26 — c'est FAUX depuis. Un étage se juge désormais sur le SOUS-ENSEMBLE
    qu'il couvre (`_quality_scalars`) : un seul modèle non mesuré ne fait plus tomber le lot
    entier sur la taille. Il perd sa place au classement (dernier ici), il ne la fait plus
    perdre aux autres. La phrase retirée ajoutait que la couverture partielle était « une
    incitation à compléter l'appariement, pas un bug » : elle l'était en intention, elle
    faisait tirer le PLUS GROS en pratique (mesuré sur le tirage dev — qwen3.6:35b préféré à
    qwen3.8 qui le bat de 16 points en coding et pèse 6 Go de moins).

    Effet sur l'existant : nul tant que `sync_benchmarks` n'a pas tourné (benchmark_index
    NULL partout → étage inerte) ; ensuite, les lots 100 % appariés (LLM Ollama) passent
    sur la mesure tierce.
    """
    # L'ÉCHELLE DES SIGNAUX vit désormais dans `_quality_scalars` (02/09) — un seul
    # domicile pour le TRI (ici) et le SCORE pondéré du curseur (`_best_by_vram`) :
    # sous-indice de domaine (2026-08-19 : qwen3.8 = 52,0 en général, 68,1 en coding —
    # un rôle codegen trie là-dessus) s'il compare au moins deux modèles du lot (« si TOUT le
    # lot le porte » jusqu'au 2026-09-26, cf. `_quality_scalars`), sinon benchmark tiers
    # COMPARABLE (jamais `benchmark_index` nu : un WER se trie à l'envers d'un Elo, seul
    # le module qui écrit l'échelle connaît son sens), sinon a priori, sinon VRAM.
    scalars, _ = _quality_scalars(pool, family)

    # ⚠ `.get` depuis le 2026-09-26 : l'échelle ne couvre plus que le sous-ensemble
    # COMPARABLE, donc un modèle hors échelle n'a pas de valeur. Il passe DERNIER (`-inf`)
    # plutôt que de faire tomber tout le lot d'un étage — ce qu'il provoquait avant.
    # Dernier, pas « nul » : il reste choisi s'il est le seul candidat.
    def sort_key(m):
        return (m.is_loaded, scalars.get(id(m), float('-inf')))
    return sort_key


#: Curseur de QUALITÉ — échelle CONTINUE 0-100 (décision Fabien 02/09, remplaçant les
#: 3 politiques discrètes du même matin : « l'intention ne devrait pas être un
#: branchement, elle devrait être un POIDS dans le score » — 3 crans ne savaient
#: désigner que 3 candidats sur N). La valeur voyage TELLE QUELLE (0-100) de l'UI au
#: score ; les presets sont des POSITIONS NOMMÉES sur l'échelle, pas des stratégies.
QUALITY_DEFAULT = 50
#: (clé, libellé, position) — trio canonique Rapide/Équilibré/Qualité (« Précis » était
#: trop étroit face à une conversion ou une synthèse ; le converter garde sa nuance en
#: sous-libellé local « Rapide (web) »). Partagé par le slider (graduations), les barres
#: de presets de LOT et le filemanager — un seul domicile.
QUALITY_PRESETS = (
    ('fast', 'Rapide', 15),
    ('balanced', 'Équilibré', 50),
    ('quality', 'Qualité', 85),
)
#: Au-delà de ce cran, la qualité prime au point d'ASSUMER le coût : le budget VRAM
#: cesse de borner (offload ou attente AWAITING_RESOURCES) et la préférence au modèle
#: RÉSIDENT s'efface (un petit modèle déjà chargé ne vole plus le tirage).
QUALITY_OFFLOAD_THRESHOLD = 80

#: Tolérance : les 3 politiques de la 1ʳᵉ implémentation (stockées quelques heures) et
#: les clés de presets résolvent vers leur position — rien de reçu ne casse un lancement.
_NAMED_QUALITY = {'fast': 15, 'balanced': 50, 'precise': 85, 'quality': 85}


def _quality_weight(value) -> float:
    """0-100 (nombre, chaîne, ou position nommée) → poids [0,1]. Inconnu = équilibré."""
    if isinstance(value, str):
        named = _NAMED_QUALITY.get(value.strip().lower())
        if named is not None:
            value = named
    try:
        v = float(value)
    except (TypeError, ValueError):
        v = QUALITY_DEFAULT
    return max(0.0, min(100.0, v)) / 100.0


def is_cloud(model) -> bool:
    """Ce modèle s'exécute-t-il CHEZ UN TIERS ? Lit le champ DÉCLARÉ (`AIModel.execution`),
    jamais un proxy.

    ⚠ Le proxy tentant — `vram_gb == 0` — est FAUX : il confond « je n'ai pas mesuré sa
    VRAM » (inconnu, donc prudence) et « il n'en consomme aucune ici » (distant, donc hors
    de cet axe). C'est cette confusion qui faisait d'un modèle distant le PIRE du lot sur
    les deux axes à la fois (cf. `_quality_scalars` et le terme de coût de `_best_by_vram`).
    """
    from wama.model_manager.models import EXECUTION_CLOUD
    return getattr(model, 'execution', None) == EXECUTION_CLOUD


def resident_keys() -> set:
    """Les clés de catalogue RÉSIDENTES sur la carte, lues une fois au registre VRAM partagé
    (`resource_governor.resident_models`, Ollama compris par la synchro de `/api/ps`). Vide si le
    registre ne se lit pas."""
    try:
        from wama.common.services.resource_governor import resident_models
        return set(resident_models())
    except Exception as e:
        logger.debug(f"[model_selector] résidence indisponible : {e}")
        return set()


def is_loaded(model, residents: set) -> bool:
    """Ce modèle est-il DÉJÀ chargé ? Résident au registre (`resident_keys`) ou `AIModel.is_loaded`.
    `is_loaded` seul ne suffit pas : rien n'écrit `True` pour un modèle chargé dans un AUTRE process
    (worker, service de voix) — le registre partagé, lui, traverse les process ; `is_loaded` reste la
    vérité pour les sources qui la tiennent (Ollama via `/api/ps`). Une règle, lue par `prefer_loaded`
    et par le lot de l'assistant (`development_models.responsive_lot`, 2026-12-21)."""
    return bool(getattr(model, 'is_loaded', False)) or getattr(model, 'model_key', None) in residents


def _family_anchors(keyed: dict, family) -> list:
    """Parmi les clés de `keyed` (clé → modèles), celles dont la tâche PRINCIPALE déclare `family`
    pour sa note (`measures.task_family`) : les modèles que la comparaison sur les items communs
    garde en dernier. Vide sans famille."""
    if not family:
        return []
    from wama.common.catalog.measures import task_family
    from ..models import canonical_task

    def own(m):
        caps = getattr(m, 'capabilities', None) or {}
        return canonical_task(str(caps.get('task') or '').strip().lower())

    return [k for k, ms in keyed.items() if any(task_family([own(m)]) == family for m in ms)]


def _internal_values(batch, requires=None, family=None, usage=None, item_group='') -> tuple:
    """Étage MESURE INTERNE — `({id(m): valeur}, paires indiscernables, sens, restriction,
    empruntées)` : la valeur (plus haut = mieux) des modèles du lot mesurés par WAMA sur la MÊME échelle et le MÊME jeu de
    références (`internal_quality.internal_scores`, `reference_set`), `({}, set(), '', '', set())` si rien ne
    s'y compare ; les paires `{frozenset({id(a), id(b)})}` que la mesure ne DISTINGUE pas
    (2026-12-01, `internal_quality.indistinguishable_pairs` — cf. `_without_costlier_twins`) ; le
    sens de l'échelle retenue (`direction`, 2026-12-07 : le seuil de qualité le lit) ; et les modèles qui
    LISENT la note d'un jumeau (`measured_on`, 2026-12-27 : `QualityLadder.borrowed`).

    Branché le 2026-10-14 (Q3, `WAMA_QUALITE §4.1`, tranchée par Fabien : générique). Trois règles,
    toutes déjà écrites ailleurs et reprises telles quelles :
      • une POPULATION : deux modèles ne se comparent que mesurés sur exactement les mêmes
        références (`internal_quality`) — et il en faut au moins DEUX dans le lot, sinon le seul
        mesuré gagnerait par défaut ;
      • le SENS voyage avec l'échelle (`direction`) : un LPIPS ou un taux manqué se lisent à
        l'envers d'un score ;
      • UNE échelle ou aucune : si le lot se compare sur plusieurs (des détecteurs mesurés sur les
        visages ET sur les plaques), on ne choisit pas laquelle compte — l'étage s'abstient, et le
        tri descend d'un étage comme avant. *Mieux vaut l'égalité qu'un classement inventé.*
    Sauf quand l'EXIGENCE du tirage dit laquelle compte (2026-12-01, décision de Fabien, la
    profondeur : l'ordre et les mètres) : une mesure rangée dit la capacité qu'elle départage
    (`requirement`, `internal_quality.internal_scores`) ; un tirage qui exige cette capacité
    (`requires`) lit cette mesure-là, un tirage qui n'exige rien — ou rien qu'une mesure départage
    — lit celle qui n'en départage aucune. Une seule reste : elle compte ; sinon, l'étage s'abstient
    comme avant.
    Et la FAMILLE demandée (2026-12-06, décision de Fabien : « adapter la sélection automatique du
    modèle en fonction de ce qu'il fait le mieux ») — `benchmark_family`, le même paramètre que
    l'étage des bancs tiers : la mesure restreinte aux items de cette famille (les pages manuscrites
    d'un banc de lecture, `internal_quality.FAMILIES_KEY`) passe devant la mesure entière quand au
    moins deux modèles du lot la portent ; sinon la mesure entière compte, comme sans famille.
    Et l'USAGE de la card (2026-12-19, `WAMA_QUALITE §10.13` M5 marche 2 — décision 2 : « une card
    tire sur la mesure de son usage, à défaut sur le jeu entier ») : la mesure restreinte aux
    références des jeux qui le servent (`internal_quality.usage_tag`) passe après la famille et
    devant la mesure entière, aux mêmes conditions (deux modèles au moins). `restriction` : la
    famille ou l'usage retenu, '' pour la mesure entière — la prévision le dit.
    Et le GROUPE d'items demandé dans la famille (2026-12-25, décision de Fabien : « la comparaison
    devrait se faire par couple de langues ») — `item_group` de `select_model`, la paire d'une
    traduction (`measures.translation_group`) : sa part (`internal_quality.group_family`) passe devant
    la famille entière quand au moins deux modèles la portent ; sinon la famille entière compte.
    Et, entre les deux, les REPLIS du groupe (même jour, décision 5 de Fabien : « oui, mais pas en
    silence ») — `measures.group_fallbacks`, les paires de la même langue cible : un repli se DIT (la
    `restriction` rendue nomme le groupe retenu, la prévision et la console de la card la lisent) et
    se CONSIGNE (journal)."""
    keyed = {}
    for m in batch:
        if getattr(m, 'model_key', ''):
            keyed.setdefault(m.model_key, []).append(m)
    if len(keyed) < 2:
        return {}, set(), '', '', set()
    try:
        from wama.common.catalog.measures import group_fallbacks
        from .internal_quality import group_family, internal_scores, usage_tag
        wider = group_fallbacks(item_group or '') if family else []
        # Sur les items COMMUNS d'un même jeu (2026-12-24, décision de Fabien : « comparaison sur
        # les phrases communes ») : une note de 28 paires se compare à une de 2 sur leurs 2 paires.
        # Les modèles dont la tâche porte la famille demandée (`measures.TASK_FAMILIES` : le traducteur
        # pour la note de traduction) sortent en DERNIER des items communs — au classement comme à
        # l'admission (`_measured_alongside`, relecture à neuf du 2026-12-25).
        anchors = _family_anchors(keyed, family)
        scores = internal_scores(list(keyed), family=family or '', usage=usage or '', common=True,
                                 anchors=anchors, group=[item_group or '', *wider])
        grouped = group_family(family or '', item_group or '')
        fallbacks = [group_family(family or '', g) for g in wider]
    except Exception:
        logger.debug('[model_selector] mesures internes illisibles', exc_info=True)
        return {}, set(), '', '', set()
    groups, note_of, borrowed = {}, {}, set()
    for key, entries in scores.items():
        for e in entries:
            group = (e['scale'], e['reference_set'], e['direction'], e['metric'], e['protocol'],
                     e.get('requirement') or '', e.get('family') or '')
            groups.setdefault(group, {})[key] = e['value']
            note_of[(group, key)] = e.get('note_of') or key
            if e.get('measured_on'):
                borrowed.add((group, key))
    # Deux MODÈLES au moins, pas deux clés : le même modèle chez deux fournisseurs lit une seule note
    # (`internal_quality._with_shared_notes`, 2026-12-27), ou en a deux par choix explicite — dans les deux
    # cas il ne se compare pas à lui-même.
    from .internal_quality import distinct_models
    noted = {g: {note_of[(g, key)] for key in values} for g, values in groups.items()}
    model_of = distinct_models({key for keys in noted.values() if len(keys) >= 2 for key in keys})
    comparable = [(g, values) for g, values in groups.items()
                  if len(noted[g]) >= 2 and len({model_of[key] for key in noted[g]}) >= 2]
    # Le groupe demandé (la paire d'une traduction), puis la famille demandée, si au moins deux
    # modèles les portent ; sinon l'usage de la card ; sinon les mesures entières.
    tag = usage_tag(usage or '')
    taken = [(g, values) for g, values in comparable if grouped and g[6] == grouped]
    for wider_family in fallbacks if grouped and not taken else ():
        taken = [(g, values) for g, values in comparable if g[6] == wider_family]
        if taken:
            logger.info('[model_selector] paire %s : moins de deux modèles notés — repli sur %s',
                        item_group, wider_family.rpartition('/')[2])
            break
    if grouped and not taken:
        logger.info('[model_selector] paire %s : aucun repli noté — la note entière classe', item_group)
    comparable = (taken
                  or [(g, values) for g, values in comparable if family and g[6] == family]
                  or [(g, values) for g, values in comparable if tag and g[6] == tag]
                  or [(g, values) for g, values in comparable if not g[6]])
    if len(comparable) > 1:
        # La mesure de l'exigence du tirage ; à défaut (rien d'exigé, ou une exigence qu'aucune
        # mesure ne départage), la mesure qui n'en départage aucune.
        wanted = set(requires or ())
        comparable = ([(g, values) for g, values in comparable if g[5] in wanted]
                      or [(g, values) for g, values in comparable if not g[5]])
    if len(comparable) > 1:
        # Plusieurs ÉCHELLES d'une tâche (WER et CER d'une transcription) : la principale déclarée
        # tranche (`measures.PRINCIPAL_METRICS`, décision ④ du 2026-12-20) ; sans elle, abstention.
        from wama.common.catalog.measures import model_task, principal_metric
        principal = principal_metric(model_task(m) for m in batch)
        comparable = [(g, values) for g, values in comparable if g[3] == principal] or comparable
    if len(comparable) != 1:
        return {}, set(), '', '', set()
    chosen, values = comparable[0]
    _scale, _refs, direction, metric, protocol, _requirement, chosen_family = chosen
    readers = {}
    for key in values:
        readers.setdefault(note_of[(chosen, key)], []).append(key)
    sign = -1.0 if direction == 'lower' else 1.0
    try:
        from .internal_quality import indistinguishable_pairs
        twins = indistinguishable_pairs(sorted(readers), metric, protocol, direction, chosen_family,
                                        common=True)
    except Exception:
        logger.debug('[model_selector] comparaison appariée illisible', exc_info=True)
        twins = set()
    ties = {frozenset((id(a), id(b))) for pair in twins
            for key_a in readers[sorted(pair)[0]] for key_b in readers[sorted(pair)[1]]
            for a in keyed[key_a] for b in keyed[key_b]}
    # … et ceux qui lisent la même note SONT le même modèle : à égalité, par construction.
    ties |= {frozenset((id(a), id(b))) for keys in readers.values()
             for position, key_a in enumerate(keys) for key_b in keys[position + 1:]
             for a in keyed[key_a] for b in keyed[key_b]}
    return ({id(m): sign * value for key, value in values.items() for m in keyed[key]}, ties,
            direction, chosen_family,
            {id(m) for key in values if (chosen, key) in borrowed for m in keyed[key]})


def _quality_scalars(pool, family=None):
    """Valeur de QUALITÉ scalaire par modèle — l'ÉCHELLE DES SIGNAUX, en un seul domicile.

    Même règle qu'avant sur le FOND (a priori < benchmark tiers < mesure interne, jamais
    deux échelles mélangées) : sous-indice de domaine, sinon benchmark comparable, sinon
    a priori, sinon la VRAM en PROXY assumé. `_rank_key` (le tri) et le score pondéré
    (le curseur) lisent tous deux ce barème.

    ⚠⚠ CE QUI CHANGE LE 2026-09-26 (demande de Fabien) : UN ÉTAGE SE JUGE SUR LE
    SOUS-ENSEMBLE QU'IL COUVRE, plus sur « tout le lot ou rien ».

    Le « tout ou rien » visait juste — ne jamais normaliser deux échelles ensemble — mais il
    punissait le lot entier pour UN modèle non mesuré, et le repli est la VRAM, c'est-à-dire
    la TAILLE. Mesuré ce jour sur le tirage de développement :

        qwen3.8:latest    coding 58,2   17 Go     ← le meilleur, et le plus léger
        qwen3.6:35b       coding 41,9   23 Go     ← celui qui était tiré
        albert:gemma-4-31b-it   coding 43,4
        albert:gpt-oss-120b     coding ABSENT     ← à lui seul, il faisait tomber l'étage

    Un seul score manquant → repli VRAM → « le meilleur » devenait « le plus gros », ce que
    la docstring de `_best_by_vram` dément elle-même (un MoE : la qualité d'un 36B au coût
    d'un 3B). *Un lot ne se juge pas au modèle qu'on n'a pas mesuré.*

    On compare donc CEUX QUI PARTAGENT L'ÉCHELLE, et le pool effectif du classement est
    restreint à eux (l'appelant lit les clés du dict) : un modèle non mesuré ne gagne pas
    par défaut, et ne fait plus perdre les autres. L'étage benchmark garde sa double
    condition — mesuré ET échelle unique — appliquée au sous-ensemble mesuré.

    ⚠ LE PROXY VRAM NE COUVRE QUE LE LOCAL. Un modèle distant n'a pas de taille ici ; le
    classer à 0 en faisait le pire du lot, alors que sa VRAM est nulle par NATURE et non par
    médiocrité. Il sort donc de cet étage — c'est la distinction local/distant demandée par
    Fabien le 26/09, désormais lue sur le champ `execution` et non devinée d'un `vram_gb`.

    Retour : ({id(m): valeur} sur le sous-ensemble COMPARABLE, proxy_vram) — le drapeau dit
    si la « qualité » n'est que la taille (utile aux appelants pour doser leur confiance).
    L'étage qui a classé et ses bornes : `_quality_ladder`, dont ceci est la lecture courte.
    """
    ladder = _quality_ladder(pool, family)
    return ladder.values, ladder.proxy_vram


#: Ce qu'un étage dit à l'utilisateur, dans la prévision (Q10 marche 2, 2026-11-12) — le libellé vit
#: à côté des étages, la page n'en écrit aucun. `vram` et `none` : aucune note ne classe le lot.
STAGE_LABELS = {
    'internal': 'mesure WAMA',
    'family': 'banc tiers (sous-indice)',
    'unified': 'bancs tiers (indice unifié)',
    'benchmark': 'banc tiers',
    'common_scale': 'banc tiers (échelle commune)',
    'percentile': 'rang centile des bancs',
    'shared_scale': 'banc tiers (échelle la plus partagée)',
    'prior': 'a priori déclaré',
    'vram': 'taille seule, aucune note',
    'none': 'aucune note',
}


def _restriction_label(ladder) -> str:
    """L'usage sur lequel la mesure interne retenue est restreinte, en clair (« , usage Réunion »,
    `USAGE_PROFILES`), ou son GROUPE d'items (« , en-pl » : la paire d'une traduction,
    `internal_quality.group_family`) ; '' pour la mesure entière ou une famille (non dite, comme
    avant)."""
    from .internal_quality import GROUP_SEP, USAGE_TAG
    restriction = getattr(ladder, 'restriction', '') or ''
    if getattr(ladder, 'stage', '') == 'unified' and restriction:
        # La FAMILLE de l'indice unifié qui a classé le lot (`unified_index.family_label`) : un lot
        # de transcription se classe en anglais OU en français, et la prévision le dit.
        return f', {restriction}'
    if GROUP_SEP in restriction and not restriction.startswith(USAGE_TAG):
        # La paire (« , en-pl »), ou son repli dit en clair (« , vers pl, même langue cible »).
        from wama.common.catalog.measures import group_label
        return f', {group_label(restriction.rpartition(GROUP_SEP)[2])}'
    if not restriction.startswith(USAGE_TAG):
        return ''
    from wama.common.manifests.builtin.dataset import USAGE_PROFILES
    name = restriction[len(USAGE_TAG):]
    return f", usage {(USAGE_PROFILES.get(name) or {}).get('label') or name}"


#: Le choix d'un modèle SANS note, gagnant même au pire (`unrated_verdicts`).
UNRATED_WIN_LABEL = 'le plus léger, coût mesuré, sans note'


def _unrated_win_label(ladder, model) -> str:
    """Ce que la prévision dit d'un modèle sans note tiré : PLACÉ par un étage inférieur (complément
    de la cascade, 2026-12-24 — « placé par le rang centile des bancs, coût mesuré »), sinon tiré sur
    ses seules bornes (`UNRATED_WIN_LABEL`)."""
    place = (ladder.placed or {}).get(id(model))
    if not place:
        return UNRATED_WIN_LABEL
    return f"placé par {STAGE_LABELS.get(place[2], place[2])}, coût mesuré"


class QualityLadder(NamedTuple):
    """Ce que l'échelle des signaux rend pour UN lot (2026-11-12, Q10 — `WAMA_QUALITE §0`).

    `values` : `{id(m): valeur ordonnable}` des modèles que l'étage retenu note ; `proxy_vram` : la
    « qualité » n'est que la taille ; `stage` : l'étage qui a classé ; `bounds` : `(bas, haut)`
    ordonnables de la POPULATION de son échelle quand elle est connue (le rang centile vit dans
    0-100 par construction ; une échelle de banc, par l'étendue que la synchro écrit), None sinon —
    l'appelant borne alors par le lot. Les bornes servent à juger un modèle SANS note sans jamais
    lui inventer une valeur (`selection_verdicts`). `ties` : les paires `{frozenset({id(a),
    id(b)})}` que l'étage ne DISTINGUE pas (seule la mesure interne porte ses items, donc son
    incertitude — `_internal_values`)."""
    values: dict
    proxy_vram: bool
    stage: str
    bounds: Optional[tuple] = None
    ties: frozenset = frozenset()
    #: Le sens de la mesure interne retenue ('lower' : un TAUX D'ERREUR, 0 = parfait), '' ailleurs
    #: — ce qui rend le seuil de qualité lisible (`_below_quality_floor`).
    direction: str = ''
    #: La part de la mesure interne retenue : une famille, `usage:<usage>` (`internal_quality.
    #: usage_tag`), '' pour la mesure entière ; à l'étage `unified`, la famille de l'indice qui a
    #: classé le lot — la prévision dit sur quoi le tirage a classé.
    restriction: str = ''
    #: `{id(m): (bas, haut, étage, rang)}` des modèles que l'étage ne note pas, PLACÉS parmi ceux qu'il note
    #: par un étage inférieur (`_placed_by_lower_stages`, complément de la cascade du 2026-12-24) ;
    #: None quand le placement n'a pas été demandé (`_quality_ladder(place=True)`).
    placed: Optional[dict] = None
    #: `{id(m)}` des modèles dont la note est celle du MÊME modèle chez un autre fournisseur : à score égal,
    #: celui qui a été mesuré passe devant (2026-12-27 — sans cela l'ordre des noms décidait).
    borrowed: frozenset = frozenset()


def _quality_ladder(pool, family=None, requires=None, usage=None, language='',
                    place=False, item_group='') -> QualityLadder:
    """L'échelle des signaux de `_quality_scalars`, avec l'étage et les bornes (cf. `QualityLadder`).
    Les règles des étages sont celles de `_quality_scalars` — elles vivent ICI (`_ladder_stages`).
    `requires` : ce que le tirage exige des modèles (`select_model`) — il choisit la mesure interne
    qui compte quand le lot en a plusieurs (`_internal_values`). `language` : la langue que la card
    déclare — elle choisit la famille de l'indice unifié (`unified_index.lot_capacities`).
    `item_group` : le groupe d'items de la famille que la mesure interne lit d'abord (la paire d'une
    traduction, `_internal_values`).

    ⚠ UN ÉTAGE CLASSE S'IL COMPARE (2026-11-10, régression du Composer relevée par Fabien : « on ne
    laisse pas un tel piège en suspens »). La règle de la mesure interne — au moins DEUX modèles,
    « sinon le seul mesuré gagnerait par défaut » — vaut pour tous les étages de qualité. Mesuré :
    depuis `966bd5f0b` (10/10), MiniMax Music 3 porte une note AA et il est le SEUL du lot
    `text-to-music` ; l'étage benchmark le classait seul, les a priori déclarés des quatre autres
    (YuE2 67,3 au-dessus de lui) n'étaient plus lus, et le curseur rendait MiniMax (13 Go) à TOUTES
    les positions, rapide compris. Un étage qui ne couvre qu'UN modèle cède donc la place au premier
    étage inférieur qui en compare plusieurs ; si aucun ne compare, il garde la sienne (un modèle noté
    passe encore devant un modèle que rien ne note). La VRAM n'est pas un étage de qualité : elle ne
    prend la place de personne.

    `place` — LE COMPLÉMENT DE LA CASCADE (décision de Fabien, 2026-12-24 : « on prend les modèles
    qui sont au niveau le plus élevé de la cascade et on complète si d'autres modèles ont des notes
    de comparaison a priori […] C'est ce principe qui règle le problème ») : chaque modèle que l'étage
    retenu ne note pas est PLACÉ parmi ceux qu'il note par le premier étage inférieur qui le note AVEC
    eux (`_placed_by_lower_stages`, `QualityLadder.placed`) — des bornes sur l'échelle retenue, jamais
    une valeur inventée ; le verdict Q10 les lit (`unrated_verdicts`)."""
    batch = list(pool)
    if not batch:
        return QualityLadder({}, False, 'none')
    stages = _ladder_stages(batch, family, requires, usage, language, item_group)
    single = None
    for ladder in stages:
        if ladder.stage == 'internal' or len(ladder.values) >= 2:
            if place:
                unrated = [id(m) for m in batch if id(m) not in ladder.values]
                if unrated:
                    ladder = ladder._replace(placed=_placed_by_lower_stages(ladder, unrated, stages))
            return ladder
        if single is None:
            single = ladder
    if single:
        return single

    sized = [m for m in batch if not is_cloud(m) and m.vram_gb]
    if sized:
        return QualityLadder({id(m): m.vram_gb for m in sized}, True, 'vram')

    # Rien de comparable dans ce lot : aucun ne prime, l'appelant départagera autrement
    # (résidence, ordre du catalogue). Mieux vaut l'égalité qu'un classement inventé.
    return QualityLadder({id(m): 0 for m in batch}, True, 'none')


def quality_order(pool, family=None, requires=None, usage=None, language='') -> list:
    """Le lot `pool` dans l'ORDRE de la cascade, du meilleur au moins bon — la lecture commune d'un
    appelant qui range plusieurs modèles au lieu d'en tirer un (2026-12-24). ⏳ Son premier appelant
    sera la couverture de l'Anonymizer (`model_coverage`, qui range ses modèles non mesurés par une
    règle à elle, `_departage`) : la session qui la tient l'y branche ; aucun appelant au code à
    cette date, hors des tests (relecteur neuf). Les modèles que l'étage
    retenu note, par sa valeur ; chaque modèle qu'il ne note pas, à la PLACE qu'un étage inférieur lui
    donne parmi eux (`_placed_by_lower_stages` : juste au-dessus du meilleur classé qu'il dépasse,
    sinon juste sous le moins bon qui le dépasse) ; ceux qu'aucun étage ne place, à la fin, dans
    l'ordre du lot. Aucune valeur n'est inventée : l'ordre seul est rendu."""
    batch = list(pool)
    ladder = _quality_ladder(batch, family, requires, usage, language, place=True)
    placed = ladder.placed or {}
    keys = {}
    for m in batch:
        if id(m) in ladder.values:
            keys[id(m)] = (ladder.values[id(m)], 1, ())
        elif id(m) in placed:
            low, high = placed[id(m)][:2]
            keys[id(m)] = ((low, 2) if low is not None else (high, 0)) + (_gap_order(placed, id(m)),)
    ranked = sorted((m for m in batch if id(m) in keys), key=lambda m: keys[id(m)], reverse=True)
    return ranked + [m for m in batch if id(m) not in keys]


def _placed_by_lower_stages(ladder: QualityLadder, unrated: list, stages) -> dict:
    """`{id(m): (bas, haut, étage, rang)}` — la place, sur l'échelle de l'étage RETENU (`ladder`), de chaque
    modèle qu'il ne note pas : le premier étage INFÉRIEUR (`stages`, l'itérateur de `_ladder_stages`
    après l'étage retenu) qui note ce modèle ET au moins un modèle classé l'encadre entre les modèles
    classés qu'il met au-dessus et au-dessous de lui. `bas` : la valeur retenue du meilleur classé
    qu'il dépasse (None : aucun), `haut` : celle du moins bon classé qui le dépasse (None : aucun).

    Ce n'est pas une valeur : c'est la règle Q10 (« ni meilleur que le meilleur, ni pire que le
    pire »), resserrée par ce qu'un étage inférieur dit de LUI et des modèles CLASSÉS ensemble
    (`PROSPECTION_PIPELINE`, « La CASCADE », complément décidé le 2026-12-24). Elle suppose que deux
    étages ordonnent les mêmes modèles dans le même sens ; un étage qui les ordonne en sens contraire
    autour du modèle (bas > haut) ne le place pas, le suivant est lu. Deux modèles que l'étage ne
    distingue pas (`ties`) ne disent rien du sens. Un modèle qu'aucun étage inférieur ne note avec
    les classés garde les bornes de l'étage retenu. `rang` ordonne les modèles d'un même intervalle
    (`_gap_order`)."""
    rated = ladder.values
    placed, waiting = {}, set(unrated)
    for depth, lower in enumerate(stages):
        if not waiting:
            break
        shared = {k: v for k, v in lower.values.items() if k in rated}
        if not shared:
            continue
        here = []
        for key in [k for k in waiting if k in lower.values]:
            value = lower.values[key]
            told = {k: v for k, v in shared.items() if frozenset((key, k)) not in lower.ties}
            above = [rated[k] for k, v in told.items() if v > value]
            below = [rated[k] for k, v in told.items() if v < value]
            if not above and not below:
                continue
            low, high = (max(below) if below else None), (min(above) if above else None)
            # Bornes égales (deux classés de même valeur, l'un au-dessus, l'autre au-dessous) : pas
            # un intervalle, une égalité que l'étage retenu ne déclare pas — on ne place pas
            # (relecteur neuf, 2026-12-24 : placé (v, v), il « gagnait » à égalité de plancher).
            if low is not None and high is not None and low >= high:
                continue
            placed[key] = (low, high, lower.stage, (-depth, value))
            here.append(key)
            waiting.discard(key)
        # Deux modèles placés dans le MÊME intervalle que cet étage ne distingue pas (`ties`) ont le
        # même rang : c'est alors le coût qui les départage, comme partout (`_without_costlier_twins`).
        for i, a in enumerate(here):
            for b in here[i + 1:]:
                if placed[a][:2] == placed[b][:2] and frozenset((a, b)) in lower.ties:
                    rank = min(placed[a][3], placed[b][3])
                    placed[a], placed[b] = placed[a][:3] + (rank,), placed[b][:3] + (rank,)
    return placed


def _gap_order(placed: dict, key) -> tuple:
    """Le rang d'un modèle PLACÉ parmi ceux qui partagent son intervalle — l'ordre que l'étage qui
    l'a placé leur donne (le plus haut dans la cascade d'abord, puis sa valeur sur cet étage) ; `()`
    pour un modèle non placé. Les bornes de deux modèles placés au-dessus du meilleur classé sont les
    MÊMES (le meilleur classé) : sans ce rang, l'ordre du lot les départageait — vu par Fabien le
    2026-12-24, gemma4:12b tiré devant Gemma 4 31B que l'a priori met au-dessus."""
    place = placed.get(key)
    return place[3] if place else ()


def _ladder_stages(batch, family=None, requires=None, usage=None, language='', item_group=''):
    """Les ÉTAGES de l'échelle des signaux, dans leur ordre — un `QualityLadder` par étage qui note
    au moins un modèle du lot, calculés à la demande (un générateur : `_quality_ladder` s'arrête au
    premier qui compare, et ne lit les étages inférieurs que pour placer les modèles sans note)."""
    from .benchmark_sync import (STALE_KEY, benchmarks_comparable, common_scale, current_note_views,
                                 most_shared_scale, orderable_value, scale_population_bounds,
                                 scale_se, shared_percentile_values)
    from .unified_index import noise_ties

    def scale_ties(items, scale, owner=None):
        # L'ÉGALITÉ DANS LE BRUIT des étages d'une SEULE échelle (2026-12-24, Fabien : « commence
        # par l'égalité dans le bruit ») : la règle de l'indice unifié (`noise_ties`), sur l'écart-type
        # que la source publie (l'Arena). Ses paires se départagent comme celles de la mesure WAMA :
        # le moins coûteux reste (`_without_costlier_twins`). `owner` ramène une lecture à son modèle.
        ties = noise_ties({id(m): (v, scale_se(m, scale), None) for m, v in items})
        if owner is None:
            return ties
        return frozenset(frozenset(owner[k] for k in pair) for pair in ties)

    def _family_score(m):
        # Un sous-indice PÉRIMÉ (`STALE_KEY` : plus aucune source ne le confirme) ne classe pas
        # (2026-11-08, demande de Fabien : « les meilleurs modèles disponibles » pour le code).
        # Cet étage ne classe QUE ceux qu'il couvre : AA v5 ne publie plus `coding`, et la seule
        # note v4 périmée d'`ilaas:qwen-3.6-35b-instruct` (41,9) en écartait qwen3.8 et
        # gemma-4-31b, notés frais par l'Arena. La note reste gardée, marquée (décision du
        # 2026-11-02) ; depuis le 2026-12-05, les étages inter-échelles ne la comparent plus à une
        # note actuelle que par son pont (`benchmark_sync.current_notes`).
        meta = getattr(m, 'benchmark_meta', None) or {}
        if meta.get(STALE_KEY):
            return None
        return (meta.get('family_scores') or {}).get(family)

    # Étage MESURE INTERNE — celui qui « primera toujours » (contrainte `qc.py`, ROADMAP §16.5),
    # en tête depuis le 2026-10-14 (Q3) : ce que WAMA a mesuré lui-même, sur une référence,
    # passe devant tout banc tiers et tout a priori (`_internal_values`).
    internal, ties, direction, restriction, borrowed = _internal_values(
        batch, requires, family, usage, item_group)
    if internal:
        yield QualityLadder(internal, False, 'internal', ties=frozenset(ties), direction=direction,
                            borrowed=frozenset(borrowed),
                            restriction=restriction)

    def stage(values, name, bounds=None, restriction='', ties=frozenset()):
        # L'étage, s'il note au moins un modèle ; « classe-t-il ? » se juge dans `_quality_ladder`.
        return (QualityLadder(values, False, name, bounds, ties=ties, restriction=restriction)
                if values else None)

    if family:
        covered = [m for m in batch if _family_score(m) is not None]
        # Un sous-indice est mesuré sur l'échelle de SON banc : deux versions d'un indice ne se
        # comparent pas plus que leurs indices généraux (`benchmark_sync.aa_scale`, 2026-10-30).
        # Plusieurs échelles parmi les couverts → l'étage s'abstient, comme la mesure interne.
        scales = {(getattr(m, 'benchmark_meta', None) or {}).get('scale') for m in covered}
        ladder = (stage({id(m): _family_score(m) for m in covered}, 'family')
                  if len(scales) == 1 else None)
        if ladder:
            yield ladder

    # Étage INDICE UNIFIÉ (M8 marche 2, 2026-12-20 — `PROSPECTION_PIPELINE`, « Indice unifié »,
    # décision 8) : la capacité que la synchro a tirée des notes BRUTES de tous les bancs d'une même
    # famille, reliés par leurs modèles communs, sur un ancrage figé. Il remplace les étages « banc
    # unique / échelle commune / centile partagé » là où il sert : deux modèles notés par deux bancs
    # différents d'une famille servie se comparent sur une seule échelle, sans rang de population.
    # Une famille non servie (non reliée, instable : la vidéo) n'y entre pas, et les étages suivants
    # la classent comme avant. (Corrigé le 2026-12-24 : « les LLM » y figuraient — la famille
    # `text-generation/capacity` est ancrée depuis la version 2 de l'indice, 2026-12-21.) La mesure
    # interne passe toujours devant.
    from .unified_index import lot_capacities
    # Ses ÉGALITÉS (2026-12-20, `unified_index.TIE_FACTOR`) se départagent comme celles de la mesure
    # WAMA : le moins coûteux reste (`_without_costlier_twins`).
    lot = lot_capacities(batch, language)
    ladder = stage(lot.values, 'unified', lot.bounds, lot.family, lot.ties)
    if ladder:
        yield ladder

    # Étage benchmark TIERS : le sous-ensemble mesuré doit AUSSI partager une seule échelle
    # (un Elo et un Intelligence Index ne se classent pas ensemble — `benchmarks_comparable`).
    measured = [m for m in batch if getattr(m, 'benchmark_index', None) is not None]
    if measured and benchmarks_comparable(measured):
        scale = (getattr(measured[0], 'benchmark_meta', None) or {}).get('scale')
        ladder = stage({id(m): orderable_value(m) for m in measured}, 'benchmark',
                       scale_population_bounds(measured),
                       ties=scale_ties([(m, orderable_value(m)) for m in measured], scale))
        if ladder:
            yield ladder

    # LES ÉTAGES INTER-ÉCHELLES ne lisent pas une note RETIRÉE à côté d'une note actuelle
    # (2026-12-05, décision de Fabien — `benchmark_sync.current_notes`) : elle n'y entre que par son
    # pont, estimé sur une échelle actuelle, sinon son modèle y est « sans note ». Les étages lisent
    # des LECTURES (le modèle, ou sa note pontée) ; leurs valeurs reviennent au modèle.
    views, of_models = current_note_views(batch)
    measured_views = [v for v in views if getattr(v, 'benchmark_index', None) is not None]
    # Une lecture → son modèle du lot (`of_models` ramène des valeurs ; les égalités, des paires).
    owner = {view_id: model_id for model_id, view_id in of_models({id(v): id(v) for v in views}).items()}
    by_id = {id(v): v for v in views}

    # Étage ÉCHELLE COMMUNE (2026-10-30, décision de Fabien) : des porteurs différents, mais une
    # échelle que TOUT le sous-ensemble mesuré porte aussi (l'Arena derrière un porteur AA) — la
    # valeur sur cette échelle avant le rang centile (`benchmark_sync.common_scale_values`).
    common_name, _direction, common_values = common_scale(measured_views)
    ladder = stage(of_models(common_values), 'common_scale',
                   scale_population_bounds(measured_views, common_name) if common_name else None,
                   ties=scale_ties([(by_id[k], v) for k, v in common_values.items()], common_name,
                                   owner))
    if ladder:
        yield ladder

    # Étage RANG CENTILE — la lecture INTER-ÉCHELLES (branché le 2026-09-26, demande de Fabien).
    # `benchmark_sync.percentile_rank` a été écrit le 01/09 pour exactement cette question
    # (« ramener toute valeur entre 0 et 100 pour pouvoir comparer »), il est calculé et STOCKÉ
    # à chaque synchro… et la sélection ne le lisait pas. Mesuré le 26/09 : **55 modèles
    # mesurés sur 55 en portent un**, sur 11 échelles — dont les distants, qu'Albert note en
    # `aa_intelligence_index` et Anthropic en `arena_elo_text`. Sans cet étage, un lot mixte
    # local+Albert+Anthropic tombait d'un cran, et le cran d'après est la TAILLE.
    #
    # ⚠ Il vient APRÈS la valeur brute, jamais avant : à échelle unique, le score exact dit
    # plus que le rang. Il ne perd personne au passage — le rang est écrit en même temps que
    # `benchmark_index`, donc il couvre exactement le même sous-ensemble.
    # ⚠⚠ SES DEUX RÉSERVES, écrites dans sa docstring et à redire partout où il sert :
    # il est ORDINAL (90ᵉ et 80ᵉ centile ne veulent pas dire « 10 % meilleur »), et il dépend
    # de la POPULATION de son banc, qui contient des modèles fermés qu'on ne fait pas tourner —
    # être médian chez AA n'est pas être médian chez soi. C'est un classement raisonnable entre
    # mondes, pas une mesure commune : c'est pourquoi il ne PRIME pas sur l'échelle unique.
    # ⚠ Et chaque modèle s'y lit dans la population la plus PARTAGÉE du lot (2026-11-06) : le
    # rang du seul porteur faisait comparer trois populations à des modèles que l'Arena notait
    # presque tous (`benchmark_sync.shared_percentile_values`).
    # Le rang centile vit dans 0-100 PAR CONSTRUCTION : c'est l'étendue de toute population.
    ranked = stage(of_models(shared_percentile_values(views)), 'percentile', (0.0, 100.0))
    if ranked:
        yield ranked

    # Étage ÉCHELLE LA PLUS PARTAGÉE (2026-12-04) : des bancs différents et aucun rang centile, mais
    # une échelle qui note plusieurs modèles du lot. Elle passe devant l'a priori déclaré : un
    # modèle noté ailleurs ne fait plus perdre leur note aux autres (`most_shared_scale`).
    shared_name, shared_values = most_shared_scale(views)
    ladder = stage(of_models(shared_values), 'shared_scale',
                   scale_population_bounds(views, shared_name) if shared_name else None,
                   ties=scale_ties([(by_id[k], v) for k, v in shared_values.items()], shared_name,
                                   owner))
    if ladder:
        yield ladder

    rated = stage({id(m): m.quality_index for m in batch if m.quality_index is not None}, 'prior')
    if rated:
        yield rated


def _minmax(values: dict) -> dict:
    """Normalisation min-max d'un dict {clé: nombre} vers [0,1] (lot constant → 0.5)."""
    if not values:
        return {}
    lo, hi = min(values.values()), max(values.values())
    if hi == lo:
        return {k: 0.5 for k in values}
    return {k: (v - lo) / (hi - lo) for k, v in values.items()}


def abilities_of(model) -> list:
    """Libellés des aptitudes déclarées par `model`, lus dans `ModelAbility` (la spécialité affichée à
    côté est retirée le 2026-12-21 avec la spécialité elle-même, `REMOVAL_LEDGER`).
    (Nommée `aptitudes_of` du 17 au 19/09 : identifiant français, corrigé.)

    ⚠ `ModelAbility` (`models.py`) est LE vocabulaire des aptitudes, écrit le 2026-08-05 — et il
    n'avait AUCUN consommateur. Le 17/09 j'avais écrit ici une table `APTITUDES` qui le doublait
    avec d'autres libellés : réinvention relevée par Fabien (« n'a-t-on pas réinventé quelque chose
    qui était simplement mal exploité ? »). Ce que les « rôles » de l'assistant disaient en
    épinglant des noms de modèles, le catalogue le dit par ces aptitudes — dérivées, jamais saisies.

    `completion` n'est pas affichée : c'est l'aptitude qui DÉFINIT le domaine d'un select de
    conversation, tous ses modèles la portent.
    """
    from ..models import ModelAbility

    caps = getattr(model, 'capabilities', None) or {}
    labels = [str(a.label) for a in ModelAbility
              if a is not ModelAbility.COMPLETION and caps.get(a.value)]
    return labels


def _type_filter(model_type) -> dict:
    """Filtre de CATÉGORIE, une ou plusieurs séparées par des virgules.

    Une surface peut couvrir deux catégories sans que ce soit un fourre-tout : l'assistant
    converse avec des `llm` ET des `vlm` (les modèles Claude et les modèles vision d'Albert
    répondent en texte). Le domaine reste DÉCLARÉ au schéma — ce n'est pas une absence de borne.
    """
    types = [t.strip() for t in str(model_type or '').split(',') if t.strip()]
    if not types:
        return {}
    return {'model_type__in': types} if len(types) > 1 else {'model_type': types[0]}


def _category_anchor(model_type, tasks=None):
    """Le filtre (`Q`) de la borne par CATÉGORIE d'un tirage ou d'un listage : la catégorie
    (`_type_filter`), OU — tâches demandées — un modèle qui DÉCLARE l'une d'elles dans
    `capabilities['tasks']` (2026-12-18, décision de Fabien : un modèle se classe dans chacune des
    tâches qu'il sait faire, avec la précision qu'il est multimodal). Un modèle de conversation qui
    voit reste `llm` et entre au domaine de l'OCR ; l'ancrage garde son rôle — un modèle qui ne
    déclare rien ne sort jamais de sa catégorie (`get_registry_models`, LocateAnything)."""
    from django.db.models import Q

    from ..models import listed_task_q
    type_q = Q(**_type_filter(model_type))
    listed = listed_task_q(tasks) if tasks else None
    return type_q | listed if listed is not None else type_q


def domain_q(domain: dict):
    """Le filtre (`Q`) d'un DOMAINE déclaré au schéma d'une app (`options_query` : `task`, une ou
    plusieurs séparées par des virgules, `model_type`, `modality`, `source`), ou None s'il ne
    borne rien. Même vocabulaire que `get_registry_models`, tâches traduites en canonique.

    POURQUOI (2026-10-11) : `list_ai_models(app='reader')` de l'assistant filtrait sur
    `source='reader'` et ne voyait donc aucune PROPOSITION (`source='huggingface'`) ni aucun
    modèle Ollama de l'OCR — le select du Reader, lui, lit son domaine `{'task': 'ocr'}`."""
    from django.db.models import Q

    from ..models import canonical_task, task_q
    domain = dict(domain or {})
    q = Q()
    tasks = [canonical_task(t.strip()) for t in str(domain.get('task') or '').split(',')
             if t.strip()]
    if tasks:
        # Principale OU secondaire (`capabilities['tasks']`, 2026-12-18) — même règle que le select.
        q &= task_q(tasks)
    if domain.get('model_type'):
        q &= _category_anchor(domain['model_type'], tasks)
    if domain.get('modality'):
        q &= Q(capabilities__modalities__contains=[domain['modality']])
    if domain.get('source'):
        q &= Q(source=domain['source'])
    return q if q.children else None


def _best_by_vram(models, budget_gb: Optional[float], family=None, quality_intent=None,
                  report: Optional[dict] = None, requires=None, usage=None, language='',
                  item_group=''):
    """
    Parmi `models`, le meilleur compromis QUALITÉ/COÛT au poids du CURSEUR (0-100) :

        score = w·qualité + (1−w)·légèreté        (w = curseur/100, valeurs min-max du lot)

    - curseur bas → la légèreté domine (chargement + inférence rapides — la « preview ») ;
    - curseur haut (≥ QUALITY_OFFLOAD_THRESHOLD) → le budget cesse de borner : l'offload
      ou l'attente AWAITING_RESOURCES est le prix ASSUMÉ de la qualité ;
    - entre les deux, CHAQUE cran déplace réellement l'arbitrage — sur N candidats
      admissibles, tous sont atteignables (c'était l'objection de Fabien aux 3 politiques).

    ⚠ Le nom `_best_by_vram` est conservé mais il ne dit plus la vérité depuis longtemps :
    « le plus gros qui tient » assimilait volume et qualité, ce qu'un MoE dément
    frontalement (`qwen3.6:35b` : la qualité d'un 36B au coût de calcul d'un 3B). La VRAM
    reste une CONTRAINTE (budget) et un COÛT (le terme légèreté), plus un critère seule —
    et depuis le 2026-10-11 la légèreté est la VITESSE apprise quand tout le lot en a une.

    Deux gardes MESURÉES (02/09) :
    - une VRAM inconnue (None/0) n'est pas « gratuite » : coût = PIRE du lot — Audio8
      (vram_gb=0, jamais mesurée) battait Kokoro (0,5 mesuré) sur « rapide » par accident ;
    - à score égal, la QUALITÉ départage (epsilon) — indispensable quand le lot n'a que le
      proxy VRAM : qualité et coût sont alors le MÊME axe, le score serait plat à w=0,5 ;
      l'epsilon y rétablit le comportement historique (« le plus qualitatif qui tient »).
    """
    w = _quality_weight(quality_intent)
    depasse_budget = (w * 100.0) >= QUALITY_OFFLOAD_THRESHOLD
    if budget_gb is None or depasse_budget:
        pool = models
    else:
        fit = [m for m in models if (m.vram_gb or 0) <= budget_gb]
        if not fit:
            return min(models, key=lambda m: (m.vram_gb or 0))
        pool = fit

    # L'échelle ne couvre que les modèles COMPARABLES entre eux (2026-09-26) : le classement
    # se fait sur eux, pas sur le lot entier. Un modèle que rien ne mesure ne gagne pas par
    # défaut — et il ne fait plus tomber les autres d'un étage.
    ladder = _quality_ladder(pool, family, requires, usage, language, place=True,
                             item_group=item_group)
    values = ladder.values
    rankable = [m for m in pool if id(m) in values] or pool

    # Coût = VRAM (à défaut de vitesse apprise, cf. plus bas). Trois cas, et on ne les confond plus (Fabien, 26/09) :
    #   • LOCAL mesuré        → sa VRAM ;
    #   • LOCAL jamais mesuré → PIRE coût du lot (garde du 02/09 : Audio8, `vram_gb=0` faute
    #     de mesure, battait Kokoro (0,5 mesuré) sur « rapide » par accident) ;
    #   • DISTANT             → **0** : il ne prend rien sur CETTE carte. Ce n'est pas une
    #     faveur, c'est la mesure.
    #
    # ⚠⚠ CE SCORE N'ARBITRE PAS local/distant — **c'est l'utilisateur qui admet**
    # (`UserProfile.cloud_policy` : 100 % local / cloud si WAMA est saturé / cloud autorisé),
    # appliqué EN AMONT par `allowed_cloud_keys` → `select_model(cloud_keys=…)`, et depuis le
    # 2026-12-24 (décision de Fabien) un local que ce score retient CÈDE au meilleur des distants
    # admis (`_remote_first`, « un distant admis gagne sur un local ») ; le lot entier est classé
    # d'abord, pour que ses mesures décident entre distants. (Une préférence pour le LOCAL écrite ici le
    # matin du 26/09 avait été retirée le jour même.)
    #
    # ⏳ POURQUOI `cost_tier` N'EST PAS LU ICI (question tranchée le 26/09). Le coût propre
    # d'un distant EST déclaré (`AIModel.cost_tier` : free / subscription / metered, posé par
    # source dans `external_sources`) et n'a aujourd'hui aucun consommateur qui l'ORDONNE. Le
    # brancher dans ce score demanderait d'inventer l'ordre ET des poids, et surtout de mettre
    # des euros et des gigaoctets dans un même min-max — l'équivalence que l'échelle des
    # signaux interdit. Or WAMA arbitre déjà « où partent mes données, à quel prix » à
    # l'ADMISSION, pas au classement : `cloud_policy` (l'utilisateur) et `hosting == sovereign`
    # (`dev_cloud_keys`) décident QUI entre dans le lot. C'est là qu'un arbitrage de coût a son
    # domicile — pas dans un second lieu qui divergerait du premier.
    #
    # ⭐ Et quand TOUT le lot a une vitesse APPRISE sur cette carte (2026-10-11, demande de
    # Fabien : « intégrer la vitesse dans la sélection »), c'est elle le coût : la VRAM n'était
    # que le proxy de « chargement + inférence rapides » que cette docstring nomme. Elle reste
    # le BUDGET (le filtre ci-dessus) ; la vitesse est lue dans la boucle d'ETA commune
    # (`eta_estimator.comparable_speeds`), jamais dans un magasin à part.
    from .eta_estimator import comparable_speeds
    speeds = comparable_speeds([m.model_key for m in pool])
    if speeds:
        costs = {id(m): speeds[m.model_key] for m in pool}
    else:
        costs = {id(m): (0.0 if is_cloud(m) else m.vram_gb)
                 for m in pool if is_cloud(m) or m.vram_gb}

    # MÊME QUALITÉ, MOINS CHER (2026-12-01, décision de Fabien : « un modèle plus léger et plus
    # rapide de même qualité devrait être choisi à la place du plus lent »). La normalisation du lot
    # (`_minmax`) étire tout écart : 96,2 % contre 96,3 % y devenaient 0 contre 1, et le plus lent
    # l'emportait dès le curseur moyen. Un modèle que la mesure ne distingue pas d'un modèle MOINS
    # COÛTEUX sort du lot (`_without_costlier_twins`), comme s'il n'y était pas : les bornes de la
    # normalisation ne le comptent plus, et les autres se classent comme avant.
    # LE SEUIL DE QUALITÉ (2026-12-07, décision de Fabien) : la vitesse n'achète pas un modèle que
    # la mesure dit nettement moins bon que le meilleur du lot (`_below_quality_floor`). Mesuré le
    # jour même : le Reader tirait PaddleOCR-VL au curseur 50, 82 % de tests de page échoués contre
    # 41 % pour le meilleur. Il sort du lot comme s'il n'y était pas, avant toute normalisation.
    below_floor = _below_quality_floor(rankable, ladder)
    if below_floor:
        below_ids = {id(m) for m in below_floor}
        rankable = [m for m in rankable if id(m) not in below_ids]
        pool = [m for m in pool if id(m) not in below_ids]
        values = {k: v for k, v in values.items() if k not in below_ids}
        costs = {k: v for k, v in costs.items() if k not in below_ids}
        ladder = ladder._replace(values=values)
        logger.info('[model_selector] sous le seuil de qualité (plus de %s fois les erreurs du '
                    'meilleur, ou moins d\'1/%s de ses réussites) : %s', QUALITY_FLOOR_FACTOR,
                    QUALITY_FLOOR_FACTOR, [m.model_key for m in below_floor])

    rankable, set_aside = _without_costlier_twins(rankable, ladder.ties, costs)
    if set_aside:
        aside_ids = {id(m) for m in set_aside}
        pool = [m for m in pool if id(m) not in aside_ids]
        values = {k: v for k, v in values.items() if k not in aside_ids}
        costs = {k: v for k, v in costs.items() if k not in aside_ids}
        ladder = ladder._replace(values=values)

    # Les modèles SANS note (Q10, 2026-11-12 — `WAMA_QUALITE §0`, avis du concile) : on borne ce
    # qu'on ignore au lieu de l'écarter d'office. Seul le verdict « gagnant même au pire » change le
    # choix ; « battu même au mieux » et « indéterminé » gardent le meilleur modèle noté (prudence,
    # décision de Fabien) — ils ne servent qu'à le DIRE.
    verdicts = unrated_verdicts(pool, ladder, costs, bool(speeds), quality_intent)
    if verdicts:
        logger.info('[model_selector] étage %s (bornes : %s) ; sans note : %s', ladder.stage,
                    'population' if ladder.bounds else 'lot',
                    {m.model_key: verdicts[id(m)][0] for m in pool if id(m) in verdicts})
    winners = [m for m in pool if verdicts.get(id(m), ('',))[0] == VERDICT_WINS]
    if winners:
        # À plancher égal (curseur à la qualité : le coût ne compte plus), l'ordre que l'étage qui
        # les a placés leur donne (`_gap_order`) — plus jamais l'ordre du lot ; et deux modèles que
        # cet étage ne distingue pas, le moins coûteux (un coût inconnu est le pire du lot).
        worst = max(costs.values(), default=0.0)
        choice = max(winners, key=lambda m: (verdicts[id(m)][1],
                                             _gap_order(ladder.placed or {}, id(m)),
                                             -costs.get(id(m), worst)))
    else:
        choice = intent_choice(sorted(rankable, key=lambda m: id(m) in ladder.borrowed), values, costs,
                               quality_intent)
    if report is not None:
        # Ce que le tirage a fait, pour le DIRE (Q10 marche 2) : l'étage, ses bornes, les modèles
        # comparés et le verdict de chaque modèle sans note — rempli pour l'appelant qui le demande.
        report.update({
            'stage': ladder.stage, 'bounds': 'population' if ladder.bounds else 'lot',
            'compared': [m.model_key for m in rankable if id(m) in values],
            'verdicts': {m.model_key: verdicts[id(m)][0] for m in pool if id(m) in verdicts},
            'set_aside': [m.model_key for m in set_aside],
            'below_floor': [m.model_key for m in below_floor],
            # Les modèles sans note PLACÉS par un étage inférieur (complément de la cascade, 2026-12-24)
            # et l'étage qui les a placés.
            'placed': {m.model_key: (ladder.placed or {})[id(m)][2] for m in pool
                       if id(m) in (ladder.placed or {})},
            'chosen': choice.model_key,
            # La part de la mesure qui a classé (une famille, une paire, son repli — 2026-12-25) :
            # ce qu'un lancement dit à la console de la card (`auto_model.resolve_model_choice`).
            'restriction': ladder.restriction or '',
            'basis': (_unrated_win_label(ladder, choice) if id(choice) in verdicts
                      else STAGE_LABELS.get(ladder.stage, '') + _restriction_label(ladder)),
            # Le lot n'est pas CHRONOMÉTRÉ (2026-12-19, `WAMA_QUALITE §10.13` M4) : le coût a été lu
            # à la VRAM ; les modèles locaux sans vitesse apprise ici en sont la cause — leur
            # entrée dans les mesures (`model_evaluation.enroll`) l'apprend.
            'unclocked': [] if speeds else _unclocked(pool),
        })
    return choice


#: Le SEUIL DE QUALITÉ du tirage (2026-12-07, décision de Fabien : « un seuil de qualité sous lequel
#: la vitesse n'achète plus ») — un modèle qui fait plus de FACTEUR fois les erreurs du meilleur du
#: lot, ou en réussit moins d'un FACTEUR-ième, n'est tiré à AUCUNE position du curseur. Les deux
#: faces, parce qu'un même écart se lit mal d'un seul côté : 1 % contre 3 % d'erreurs se voit aux
#: erreurs, 59 % contre 18 % de réussites aux réussites (le banc de lecture, mesuré le jour même).
QUALITY_FLOOR_FACTOR = 2.0


def _below_quality_floor(candidates, ladder: QualityLadder) -> list:
    """Les candidats que le seuil de qualité écarte (`QUALITY_FLOOR_FACTOR`), [] s'il ne s'applique
    pas. Il ne lit que la MESURE INTERNE d'un taux d'erreur (`direction == 'lower'` : erreurs /
    longueur de la référence, 0 = parfait — `internal_quality.internal_scores`) : c'est la seule
    échelle dont le zéro est connu, donc la seule où « deux fois plus d'erreurs » veut dire quelque
    chose. Un banc tiers, un a priori, la taille : rien n'est écarté. Un modèle que la mesure ne
    DISTINGUE pas du meilleur (`ladder.ties`) reste, quel que soit l'écart des moyennes : une
    différence dans le bruit n'est pas une différence."""
    if ladder.stage != 'internal' or ladder.direction != 'lower':
        return []
    rates = {id(m): -ladder.values[id(m)] for m in candidates if id(m) in ladder.values}
    if len(rates) < 2:
        return []
    best_id = min(rates, key=rates.get)
    best = rates[best_id]
    best_success = max(0.0, 1.0 - best)
    below = []
    for m in candidates:
        rate = rates.get(id(m))
        if rate is None or id(m) == best_id or frozenset((best_id, id(m))) in ladder.ties:
            continue
        more_errors = rate > QUALITY_FLOOR_FACTOR * best
        fewer_successes = (best_success > 0
                           and max(0.0, 1.0 - rate) < best_success / QUALITY_FLOOR_FACTOR)
        if more_errors or fewer_successes:
            below.append(m)
    return below


def _without_costlier_twins(candidates, ties, costs: dict) -> tuple:
    """`(gardés, écartés)` : les candidats sans ceux que la mesure ne distingue pas d'un candidat
    GARDÉ moins coûteux (`ties` : paires `{frozenset({id(a), id(b)})}`, `QualityLadder.ties`).

    On parcourt du moins coûteux au plus coûteux, et l'on ne compare qu'aux GARDÉS : une égalité ne
    se transmet pas (A ≈ B et B ≈ C ne disent pas A ≈ C) — si B s'efface devant A, C ne s'efface
    que s'il est lui-même indiscernable de A. Un coût inconnu est le PIRE du lot (garde du 02/09) :
    il ne fait écarter personne. À coût égal, rien n'est écarté (le curseur départage)."""
    if not ties or len(candidates) < 2:
        return list(candidates), []
    worst = max(costs.values(), default=0.0)

    def cost_of(m):
        return costs.get(id(m), worst)

    kept, set_aside = [], []
    for m in sorted(candidates, key=cost_of):
        if any(cost_of(k) < cost_of(m) and frozenset((id(k), id(m))) in ties for k in kept):
            set_aside.append(m)
        else:
            kept.append(m)
    if set_aside:
        logger.info('[model_selector] même qualité mesurée, plus coûteux : %s écartés au profit de %s',
                    [m.model_key for m in set_aside], [m.model_key for m in kept])
    kept_ids = {id(m) for m in kept}
    return [m for m in candidates if id(m) in kept_ids], set_aside


#: Verdicts d'un modèle SANS note sur l'échelle retenue (`unrated_verdicts`).
VERDICT_DOMINATED = 'dominated'        # battu même au mieux : écarté, et on le dit
VERDICT_WINS = 'wins'                  # gagnant même au pire : tiré, et on le dit
VERDICT_UNDETERMINED = 'undetermined'  # ni l'un ni l'autre : prudence, le meilleur noté


def _unclocked(pool) -> list:
    """Les modèles du lot sans vitesse apprise à leur lieu de calcul — ce qui empêche le lot d'être
    comparé à la vitesse (`eta_estimator.comparable_speeds`, qui l'exige de TOUT le lot : un distant
    sans vitesse apprise à sa source le bloque aussi — revérification du 2026-12-19, il était tu).
    [] pour un lot d'un seul modèle."""
    if len(pool) < 2:
        return []
    from .eta_estimator import learned_speed
    return [m.model_key for m in pool if learned_speed(m.model_key) is None]


def _cost_is_measured(model, speeds_known: bool) -> bool:
    """Le coût de ce modèle est-il MESURÉ ? — la vitesse apprise sur ce matériel (tout le lot, cf.
    `comparable_speeds`), un distant (il ne prend rien sur cette carte, par nature), ou une VRAM
    relevée au chargement (`extra_info['vram_measured']`). Une VRAM seulement déclarée ne l'est pas."""
    if speeds_known or is_cloud(model):
        return True
    from .memory_manager import measured_vram_gb
    return measured_vram_gb(model) is not None


def _known_costs(model, costs: dict, speeds_known: bool) -> list:
    """Les coûts qu'on sait de ce modèle : la vitesse apprise, 0 pour un distant, sinon sa VRAM
    déclarée (celle que le tirage compare) et son empreinte par la CASCADE commune
    (`memory_manager.model_footprint_gb` : mesurée, sans jamais descendre sous ce que pèsent ses
    poids — la mesure est un plancher). [] s'il n'en a aucun — un local à `vram_gb = 0` n'est pas
    « gratuit », il est inconnu."""
    if speeds_known or is_cloud(model):
        return [costs[id(model)]] if id(model) in costs else []
    from .memory_manager import model_footprint_gb
    footprint, _provenance = model_footprint_gb(model, offload=False)
    return [v for v in (costs.get(id(model)), footprint) if v]


def unrated_verdicts(pool, ladder: QualityLadder, costs: dict, speeds_known: bool,
                     quality_intent) -> dict:
    """`{id(m): (verdict, plancher)}` des modèles du lot que l'étage retenu ne note pas — {} quand
    tous le sont, ou quand la « qualité » n'est que la taille (aucune note du tout).

    Q10 (2026-11-12, `WAMA_QUALITE §0`, hypothèse acceptée par Fabien, bornes corrigées par le
    concile) : un modèle sans note n'est ni meilleur que le meilleur, ni pire que le pire de la
    POPULATION de l'échelle (`ladder.bounds`), du lot à défaut. Avec le score du curseur
    `S = w·q + (1−w)·(1−c)` (`intent_choice`, valeurs normalisées sur le lot), son score est un
    INTERVALLE, de largeur `w` sur le lot : l'ignorance pèse le poids que l'utilisateur donne à la
    qualité. On ne lui invente aucune valeur, on ne mélange aucune échelle.
      • battu même au mieux — sa borne haute reste sous le meilleur noté ;
      • gagnant même au pire — sa borne basse, au coût le plus défavorable, le dépasse, ET son coût
        est MESURÉ (garde du concile : un coût seulement déclaré ne fait pas gagner un inconnu) ;
      • indéterminé — sinon : prudence, le meilleur noté (décision de Fabien, aucune interface de plus).
    `plancher` départage plusieurs gagnants.
    Un modèle PLACÉ par un étage inférieur (`ladder.placed`, complément de la cascade décidé par
    Fabien le 2026-12-24) est borné par les modèles classés qui l'encadrent sur cet étage — au-dessus
    du meilleur d'entre eux, sa borne basse est le meilleur classé : il gagne dès qu'il coûte moins."""
    if ladder.proxy_vram:
        return {}
    values = ladder.values
    rated = [m for m in pool if id(m) in values]
    unrated = [m for m in pool if id(m) not in values]
    if not rated or not unrated:
        return {}
    w = _quality_weight(quality_intent)
    q, c = _minmax(values), _minmax(costs)
    best = max(w * q[id(m)] + (1.0 - w) * (1.0 - c.get(id(m), 1.0)) for m in rated)

    q_lo, q_hi = min(values.values()), max(values.values())
    if ladder.bounds:
        b_lo, b_hi = min(ladder.bounds[0], q_lo), max(ladder.bounds[1], q_hi)
    else:
        b_lo, b_hi = q_lo, q_hi
    if q_hi > q_lo:
        lo, hi = (b_lo - q_lo) / (q_hi - q_lo), (b_hi - q_lo) / (q_hi - q_lo)
    else:
        # Les notés sont à égalité (ou un seul est noté) : en unités du lot, l'écart est nul. Sur
        # une échelle dont la population est connue, l'inconnu y est alors infiniment incertain :
        # « indéterminé », on garde le noté (décision de Fabien, 2026-12-24, variante 2 — 36 tirages
        # mesurés, tous du modèle sans note vers le noté ; `WAMA_QUALITE §0`). Sans population, ou
        # curseur au coût seul : l'inconnu de part et d'autre (0,5), comme avant.
        lo, hi = (-math.inf, math.inf) if ladder.bounds and w > 0 else (0.0, 1.0)
    c_lo, c_hi = (min(costs.values()), max(costs.values())) if costs else (0.0, 0.0)

    def normalized_cost(value):
        if c_hi > c_lo:
            return (value - c_lo) / (c_hi - c_lo)
        return 0.5 if value == c_lo else (1.0 if value > c_hi else 0.0)

    def normalized_quality(value):
        return (value - q_lo) / (q_hi - q_lo) if q_hi > q_lo else 0.5

    placed = ladder.placed or {}
    verdicts = {}
    for m in unrated:
        known = _known_costs(m, costs, speeds_known)
        # « Au mieux » prend aussi le coût le plus FAVORABLE : un coût inconnu peut être le plus bas
        # du lot (0). « Au pire », le plus DÉFAVORABLE : inconnu, c'est le pire (garde du 02/09).
        best_cost = normalized_cost(min(known)) if known else 0.0
        worst_cost = normalized_cost(max(known)) if known else 1.0
        # Le COMPLÉMENT DE LA CASCADE (2026-12-24) : placé par un étage inférieur, ses bornes sont les
        # modèles classés qui l'encadrent, plus celles de la population (`_placed_by_lower_stages`).
        low, high = placed.get(id(m), (None, None))[:2]
        m_lo = lo if low is None else normalized_quality(low)
        m_hi = hi if high is None else normalized_quality(high)
        ceiling = w * m_hi + (1.0 - w) * (1.0 - best_cost)
        floor = w * m_lo + (1.0 - w) * (1.0 - worst_cost)
        # Placé AU-DESSUS d'un classé (`low`), il le dépasse strictement : l'égalité de son plancher
        # avec le meilleur score (même coût, ou curseur à la qualité) le fait gagner.
        if ceiling < best:
            verdicts[id(m)] = (VERDICT_DOMINATED, floor)
        elif (floor > best or (low is not None and floor >= best)) \
                and _cost_is_measured(m, speeds_known):
            verdicts[id(m)] = (VERDICT_WINS, floor)
        else:
            verdicts[id(m)] = (VERDICT_UNDETERMINED, floor)
    return verdicts


def intent_choice(candidates, quality: dict, cost: dict, quality_intent, key=id):
    """Le candidat que le CURSEUR rapide/qualité désigne — la règle de TOUTES les apps :

        score = w·qualité + (1−w)·(1 − coût)      (w = curseur/100, valeurs min-max)

    `quality` et `cost` sont des valeurs BRUTES par `key(candidat)` (plus haut = meilleur, plus
    bas = moins cher), normalisées sur tout ce qu'elles contiennent. Un candidat sans coût vaut
    le PIRE coût (« pas mesuré » n'est pas « gratuit », garde du 02/09) ; à score égal, la
    qualité départage. Lue par `_best_by_vram` (un modèle) et par `model_coverage` (le premier
    modèle d'une classe, rappel × vitesse) : un seul arbitrage, une seule définition."""
    w = _quality_weight(quality_intent)
    q, c = _minmax(quality), _minmax(cost)

    def score(m):
        k = key(m)
        return w * q.get(k, 0.0) + (1.0 - w) * (1.0 - c.get(k, 1.0)) + 1e-6 * q.get(k, 0.0)

    return max(candidates, key=score)


def _remote_first(models: list, cloud_keys) -> list:
    """UN DISTANT ADMIS GAGNE SUR UN LOCAL, dans tous les cas (décision de Fabien du 2026-12-24 :
    « Dans tous les cas, un distant gagne sur un local » ; déjà la règle de l'assistant,
    `development_models.responsive_lot`, et le « distant souverain pour ne pas encombrer WAMA »).
    Le PROFIL décide toujours QUI est admis (`cloud_policy` → `cloud_keys`) ; un distant qui arrive
    jusqu'ici l'a été : le local ne départage plus contre lui, il reste le recours quand aucun
    distant n'est admis, et la relève quand celui-ci tombe (bascule de la tâche). Mesuré le jour
    même : 42 tirages sur 402 où un distant était admis retenaient qwen4 ou qwen3.8 locaux. Une
    fonction à part pour qu'une photo des tirages la neutralise, sur le même arbre
    (`mock.patch.object(model_selector, '_remote_first', …)` autour de `draw_snapshot` — skill
    `implementation` §2). Un palier de PRIORITÉ explicite (`priority`) passe avant elle : un palier
    qui ne porte que des locaux ne voit pas de distant (préférence déclarée d'une app).
    ⚠ Elle s'applique au GAGNANT du lot entier, jamais au lot avant classement (`select_model._pick`) :
    retirer les locaux d'abord retirait aussi les modèles MESURÉS par WAMA qui faisaient comparer
    l'étage de la mesure interne — la photo, règle seule neutralisée, a montré 84 tirages d'OCR du
    Reader passés de LightOnOCR (distant, gagnant de la mesure WAMA) à Gemma 4 31B (distant, rang
    centile des bancs tiers). Un distant qui gagnait déjà reste donc celui qui gagnait."""
    remotes = [m for m in models if is_cloud(m)]
    return remotes if remotes and cloud_keys else models


def select_model(
    source: Optional[str] = None,
    *,
    model_type: Optional[str] = None,
    requires: Optional[List[str]] = None,
    classes: Optional[List[str]] = None,
    prefer_loaded: bool = True,
    downloaded_only: bool = True,
    vram_budget_gb: Optional[float] = None,
    candidates: Optional[List[str]] = None,
    exclude: Optional[List[str]] = None,
    name_contains: Optional[str] = None,
    priority: Optional[List[str]] = None,
    availability_probe=None,
    benchmark_family: Optional[str] = None,
    usage: Optional[str] = None,
    language: Optional[str] = None,
    quality_intent=None,
    cloud_keys=None,
    user=None,
    report: Optional[dict] = None,
    task=None,
    item_group: Optional[str] = None,
):
    """
    Choisit le meilleur `AIModel` pour `source` (valeur ModelSource), ou None.

    Args:
        source:          app/source ('transcriber', 'anonymizer', 'imager', …).
        model_type:      filtre ModelType ('speech', 'vision', …).
        requires:        capacités requises (clés truthy de `capabilities` ; repli `extra_info`).
        classes:         classes à couvrir (⊆ `capabilities['classes']` — ex. anonymizer).
        prefer_loaded:   si un candidat est déjà RÉSIDENT, le renvoyer d'office (règle
                         keep_loaded — évite un rechargement coûteux en batch). Résidence =
                         `is_loaded` (que seul Ollama tient, via /api/ps) OU le registre VRAM
                         partagé, qui traverse les process — voir le corps de la fonction.
        downloaded_only: ne considérer que les modèles téléchargés.
        vram_budget_gb:  budget VRAM explicite ; si None, lecture de la VRAM libre live.
        candidates:      restreindre à une liste de model_key.
        exclude:         les model_key à ÉCARTER — ceux qui viennent d'échouer sur cet élément
                         (`auto_model.play_drawn_model`) : un modèle résident serait retiré d'office.
        name_contains:   sous-chaîne (model_key ou name), insensible à la casse.
        priority:        ordre de préférence (sous-chaînes de model_key/name). Si fourni,
                         DOMINE la VRAM : le 1er palier de priorité ayant des candidats
                         l'emporte (utile aux apps « par moteur » à défaut délibéré, ex.
                         Transcriber whisper-first — ≠ logique VRAM-greedy).
        availability_probe: callable(AIModel)->bool — disponibilité RUNTIME au-delà du
                         catalogue (ex. import Python réellement possible). Permet de
                         couvrir les apps « backend-class » sans se fier au seul
                         is_downloaded du catalogue.
        benchmark_family: famille d'épreuves du banc tiers à privilégier ('coding', 'math' —
                         `benchmark_meta['family_scores']`, alimenté par `sync_benchmarks`).
                         Nommé `benchmark_domain` jusqu'au 2026-09-19 : « domaine » désignait
                         déjà le workflow d'une app et le thème de l'assistant.
                         Trie sur CE domaine si TOUT le lot le porte, sinon redescend d'un
                         étage. « Le meilleur » dépend de ce qu'on demande : qwen3.8 vaut
                         52,0 en général mais 68,1 en coding. Vaut aussi pour la MESURE WAMA
                         (2026-12-06) : la part d'un banc interne qui mesure cette famille
                         (le type de page d'un document lu — `_internal_values`).
        usage:           l'USAGE de la card (`manifests.builtin.dataset.USAGE_PROFILES` — réunion,
                         entretien…, 2026-12-19) : la mesure WAMA restreinte aux jeux qui le
                         servent passe devant la mesure entière (`_internal_values`).
        language:        la LANGUE que la card déclare ('fr', 'en' — 2026-12-20) : le modèle porte
                         une capacité de l'indice unifié PAR langue, celle de la card la choisit
                         (`unified_index.lot_capacities`) ; sans elle, l'étage s'abstient quand deux
                         langues notent autant de modèles.
        quality_intent:  curseur de qualité 0-100 (cf. `_best_by_vram` — poids dans le
                         score, jamais un branchement). ≥ QUALITY_OFFLOAD_THRESHOLD :
                         budget et préférence au RÉSIDENT s'effacent (un petit modèle
                         déjà chargé ne vole pas le tirage quand la qualité prime).
                         Positions nommées tolérées ('fast'/'balanced'/'quality').
        cloud_keys:      `model_key` des modèles DISTANTS que l'appelant AUTORISE (clés de
                         l'utilisateur × son niveau cloud — `cloud_models.allowed_cloud_keys`).
                         ⚠ NON-RÉGRESSION (ROADMAP §8d) : sans elle, aucun modèle distant
                         n'entre au tirage, qui est donc IDENTIQUE à celui d'avant le verrou
                         levé — sinon les scores de banc des grands modèles distants
                         gagneraient tout, en silence.
        user:            le compte POUR QUI on tire (`ROADMAP §29` étape 3) : seuls les modèles
                         qu'il voit entrent au lot (`catalogue_visible_q` — système, publics,
                         les siens, sa portée ; tout pour l'admin). Sans compte, le système et le
                         public seuls : un modèle privé n'est jamais tiré pour un inconnu.
        report:          dict que le tirage REMPLIT (Q10, 2026-11-12) : l'étage qui a classé, ses
                         bornes, les modèles comparés, le verdict de chaque modèle sans note et la
                         phrase qui dit sur quoi le choix repose (`basis`) — lu par la prévision.
        task:            la ou les tâches tirées (2026-12-18) — un modèle qui les DÉCLARE entre au lot
                         quelle que soit sa catégorie (`_category_anchor`), et celui qui ne les
                         exerce qu'en SECONDAIRE n'y reste qu'avec une note pour elles
                         (`_secondary_task_readings`).
        item_group:      le GROUPE d'items de la famille sur lequel la mesure WAMA classe d'abord
                         (2026-12-25, décision de Fabien : « la comparaison devrait se faire par
                         couple de langues ») — la paire d'une traduction, `en-pl`
                         (`measures.translation_group`) ; la famille entière quand moins de deux
                         modèles portent ce groupe (`_internal_values`). Il ne change ni l'admission
                         au lot ni les étages des bancs tiers.

    Returns:
        AIModel | None.
    """
    from django.db.models import Q
    from ..models import AIModel, EXECUTION_CLOUD, EXECUTION_LOCAL

    # `source=None` (2026-08-31) : sélection PAR CAPACITÉ, tous producteurs confondus —
    # symétrique de `get_registry_models`. C'est le mode des surfaces qui ne sont pas des
    # apps (vocalisation de l'assistant, nœud studio, passerelle converter→enhancer) : elles
    # demandent « ce qui sait faire X », pas « ce que l'app Y déclare ».
    # ⚠ `model_type` devient alors OBLIGATOIRE : sans app pour borner le lot, c'est la
    # CATÉGORIE qui empêche de charger un modèle de vision pour parler. On lève plutôt que
    # de deviner — cette fonction va faire CHARGER le modèle choisi.
    # Des `candidates` nommés bornent autant qu'une catégorie (2026-12-04) : un domaine dont les
    # tâches tombent dans deux catégories (« décrire une image » : captioning, text-generation) n'a
    # pas de `model_type`, et le tirage y rendait toujours son repli.
    if not source and not model_type and not candidates:
        raise ValueError(
            "select_model : préciser `source` (une app) ou `model_type` (une catégorie). "
            "Une sélection sans borne piocherait dans tout le catalogue.")
    qs = AIModel.objects.catalogue_visible_to(user).filter(is_available=True)
    # Distant : seulement ce que l'appelant autorise (cf. `cloud_keys`). Un modèle distant n'a
    # pas de poids ici : « téléchargé » ne le concerne pas, l'autorisation en tient lieu.
    if cloud_keys:
        qs = qs.filter(Q(execution=EXECUTION_LOCAL) | Q(model_key__in=list(cloud_keys)))
    else:
        qs = qs.exclude(execution=EXECUTION_CLOUD)
    if source:
        # Une jumelle du bac à sable tire dans les modèles de SA SOURCE (`declaring_app`).
        from wama.common.sandbox import declaring_app
        qs = qs.filter(source=declaring_app(source))
    else:
        qs = qs.filter(is_proposed=False)   # un candidat de prospection n'a pas de poids
    if downloaded_only:
        qs = qs.filter(Q(is_downloaded=True) | Q(execution=EXECUTION_CLOUD))
    if model_type:
        qs = qs.filter(_category_anchor(model_type, task))
    if candidates:
        qs = qs.filter(model_key__in=candidates)
    if exclude:
        qs = qs.exclude(model_key__in=list(exclude))

    models = list(qs)
    if name_contains:
        nc = name_contains.lower()
        models = [m for m in models if nc in m.model_key.lower() or nc in (m.name or '').lower()]

    models = [m for m in models if _supports(m, requires, classes)]

    # Grisage AUTOMATIQUE (décision Fabien 02/09, solde le pending du 31/08) : un modèle
    # POSITIVEMENT sans backend (moteur déclaré qu'aucun inventaire ne sert) sort de la
    # SÉLECTION — un tirage inlançable est toujours faux (vécu : chatterbox prévu à
    # curseur 50, refus garanti au lancement). Verdict permissif et RELU à chaque appel :
    # le backend qui apparaît ré-autorise tout seul. Le SELECT, lui, continue d'afficher
    # ces modèles — grisés avec la raison (get_registry_models) — jamais d'exclusion de
    # liste (INPUT_MODEL_MATCHING §2).
    try:
        from wama.common.backends.manager import backend_missing
        exclus = [m for m in models if backend_missing(m)]
        if exclus:
            logger.info("[model_selector] exclus du tirage (sans backend) : %s",
                        [m.model_key for m in exclus])
            models = [m for m in models if m not in exclus]
    except Exception as e:
        logger.debug(f"[model_selector] inventaire de backends indisponible : {e}")
    # Un DÉFAUT MESURÉ et validé (`model_quality.declared_defect`, 2026-10-28) sort aussi du
    # tirage : un résultat faux sans le dire est pire qu'un refus. Grisé au select, comme le
    # sans-backend.
    from .model_quality import declared_defect
    flawed = [m for m in models if declared_defect(m)]
    if flawed:
        logger.info("[model_selector] exclus du tirage (défaut mesuré) : %s",
                    [m.model_key for m in flawed])
        models = [m for m in models if m not in flawed]

    # Disponibilité runtime (au-delà du catalogue) : ex. l'import Python du backend.
    if availability_probe:
        def _probe(m):
            try:
                return bool(availability_probe(m))
            except Exception as e:
                logger.debug(f"[model_selector] probe a échoué pour {m.model_key}: {e}")
                return False
        models = [m for m in models if _probe(m)]

    # Une tâche exercée en SECONDAIRE n'entre au tirage automatique qu'avec une NOTE pour elle
    # (2026-12-18, décision de Fabien) ; le choix manuel, lui, reste toujours permis (le select).
    if task:
        # La FAMILLE que la tâche déclare pour sa note (`measures.TASK_FAMILIES`, décision B1 — Fabien,
        # 2026-12-25 : « les notes sont par tâche ») : tout tirage de la tâche la demande — le select
        # d'une app comme le service (`drawn_llm`) —, sauf famille passée par l'appelant.
        if not benchmark_family:
            from wama.common.catalog.measures import task_family
            from ..models import canonical_task
            benchmark_family = task_family(
                canonical_task(str(t).strip()) for t in
                (task if isinstance(task, (list, tuple, set)) else str(task).split(','))
                if str(t).strip()) or None
        models = _secondary_task_readings(models, task, family=benchmark_family or '')

    if not models:
        logger.info(f"[model_selector] aucun modèle pour source={source} "
                    f"(type={model_type}, classes={classes}, requires={requires})")
        return None

    budget = vram_budget_gb if vram_budget_gb is not None else get_free_vram_gb()

    # Résidence RÉELLE, lue une fois (un appel Redis, pas un par palier de priorité).
    # `AIModel.is_loaded` seul rendait `prefer_loaded` inerte : rien dans le dépôt
    # n'écrit jamais `is_loaded=True`, et de toute façon un modèle vit dans le process
    # qui l'a chargé (worker Celery, service TTS) — invisible du process qui arbitre.
    # Le registre VRAM partagé, lui, traverse les process. On garde `is_loaded` en plus :
    # il reste la vérité pour les sources qui la tiennent vraiment (Ollama via /api/ps).
    residents = resident_keys() if prefer_loaded else set()

    def _pick(pool):
        # Le lot ENTIER est classé d'abord : ses mesures (WAMA, bancs) décident tant qu'il retient
        # un distant ; un local retenu cède au meilleur des distants admis (`_remote_first`).
        best = _ranked(pool)
        remotes = _remote_first(pool, cloud_keys)
        if remotes is pool or is_cloud(_as_model(best)):
            return best
        chosen = _ranked(remotes)
        if report is not None:
            # Le tirage DIT qu'un local a cédé sa place (le classement décrit, lui, celui des distants).
            report['remote_over_local'] = getattr(_as_model(best), 'model_key', '')
        return chosen

    def _ranked(pool):
        # keep_loaded prioritaire, puis meilleur compromis — SAUF au-delà du seuil de
        # qualité : la résidence est un raccourci de COÛT, et la qualité paie ce coût.
        _w = _quality_weight(quality_intent)
        if prefer_loaded and (_w * 100.0) < QUALITY_OFFLOAD_THRESHOLD:
            loaded = [m for m in pool if is_loaded(m, residents)]
            if loaded:
                return _best_by_vram(loaded, budget, benchmark_family, quality_intent, report,
                                     requires, usage, language or '', item_group or '')
        return _best_by_vram(pool, budget, benchmark_family, quality_intent, report, requires,
                             usage, language or '', item_group or '')

    # Priorité explicite : le 1er palier ayant des candidats l'emporte (domine la VRAM).
    if priority:
        for p in priority:
            pl = p.lower()
            tier = [m for m in models if pl in m.model_key.lower() or pl in (m.name or '').lower()]
            if tier:
                choice = _as_model(_pick(tier))
                logger.info(f"[model_selector] {source} → {choice.model_key} (priorité « {p} »)")
                return choice

    choice = _as_model(_pick(models))
    logger.info(f"[model_selector] {source} → {choice.model_key} (vram_gb={choice.vram_gb}, budget={budget})")
    return choice


def _as_model(choice):
    """La LIGNE derrière une lecture (`benchmark_sync.TaskNote`) — l'appelant reçoit un `AIModel`."""
    from .benchmark_sync import TaskNote
    return choice.model if isinstance(choice, TaskNote) else choice


def _secondary_task_readings(models, task, family: str = '') -> list:
    """Le lot d'un tirage de `task`, chaque modèle qui ne l'exerce qu'en SECONDAIRE vu par sa note
    pour elle (2026-12-18, décision de Fabien : « relier la mesure à chaque tâche »).

    LA RÈGLE (accordée par Fabien le 2026-12-18) : un modèle de conversation qui voit est classé en
    `captioning` et en `ocr` (`models.MODALITY_TASKS`) ; au tirage AUTOMATIQUE d'une de ces tâches, il
    n'entre qu'avec une note pour elle — sinon un généraliste sans mesure passerait devant un
    spécialiste noté, sur la foi d'un indice qui mesure autre chose. Deux notes comptent :
      • le banc TIERS de la catégorie de la tâche (`benchmark_sync.task_note`) : il est alors vu par
        cette note (`TaskNote`), pour que les étages du tirage le comparent sur la même échelle que
        les spécialistes, jamais par son indice d'intelligence ;
      • une MESURE WAMA sur les mêmes références qu'un modèle dont c'est la tâche principale
        (`internal_quality`, la population d'une échelle) : l'étage de la mesure interne le classe.
    Sans l'une ni l'autre, il sort du lot — le select le propose toujours, au choix de l'utilisateur.
    Un modèle dont la tâche tirée est la PRINCIPALE, ou qui ne l'exerce pas, n'est pas touché.
    `family` : la famille d'épreuves du tirage (`benchmark_family`) — une mesure d'une SEULE famille
    ne vaut que pour elle (décision B1 du 2026-12-21, `_measured_alongside`)."""
    from ..models import canonical_task, is_secondary_task
    from .benchmark_sync import TaskNote, task_note

    wanted = [canonical_task(str(t).strip()) for t in
              (task if isinstance(task, (list, tuple, set)) else str(task or '').split(','))
              if str(t).strip()]
    if not wanted:
        return models

    def own(m):
        return canonical_task(((m.capabilities or {}).get('task') or '').strip().lower())

    secondary = {id(m): [t for t in wanted if is_secondary_task(m.capabilities, t)]
                 for m in models if own(m) not in wanted}
    secondary = {k: v for k, v in secondary.items() if v}
    if not secondary:
        return models
    measured = _measured_alongside(
        [m.model_key for m in models if id(m) in secondary],
        [m.model_key for m in models if own(m) in wanted], family=family)
    out, unrated = [], []
    for m in models:
        tasks = secondary.get(id(m))
        if not tasks:
            out.append(m)
            continue
        entry = next((e for e in (task_note(m, t) for t in tasks) if e is not None), None)
        if entry is not None:
            out.append(TaskNote(m, entry))
        elif m.model_key in measured:
            out.append(m)
        else:
            unrated.append(m.model_key)
    if unrated:
        logger.info("[model_selector] hors du tirage de %s (tâche secondaire sans note) : %s",
                    ','.join(wanted), unrated)
    return out


def _measured_alongside(keys, principal_keys, family: str = '') -> set:
    """Parmi `keys`, ceux qu'une mesure WAMA range sur les MÊMES références (échelle et jeu,
    `internal_quality.internal_scores`) qu'au moins un modèle de `principal_keys`. Seules comptent
    la ligne entière et la part de la famille du tirage : une ligne d'une SEULE famille (le banc du
    code) ne fait pas entrer un modèle dans les tirages des autres (décision B1, revérification du
    2026-12-21). Deux lignes de banc d'un même espace déclaré comptent sur leurs items COMMUNS (2026-12-24,
    `internal_scores(common=True)`) : une note FLORES+ de 28 paires est mesurée aux côtés d'une de 2. La
    note d'un spécialiste lue par `keys` lui-même (le même modèle servi ailleurs, `note_of`) n'est pas une
    mesure à ses côtés : il s'admettrait par elle."""
    if not keys or not principal_keys:
        return set()
    try:
        from .internal_quality import internal_scores
        # Les modèles dont c'est la tâche principale sortent en DERNIER des items communs (`anchors`) :
        # un généraliste mesuré sur d'autres phrases ne fait pas sortir le spécialiste.
        scores = internal_scores(list(keys) + list(principal_keys), family=family, common=True,
                                 anchors=principal_keys)
    except Exception:
        logger.debug('[model_selector] mesures internes illisibles', exc_info=True)
        return set()

    def notes(key):
        return {((e['scale'], e['reference_set']), e.get('note_of') or key) for e in scores.get(key) or ()
                if e.get('family', '') in ('', family)}

    shared = {}
    for principal in principal_keys:
        for group, note in notes(principal):
            shared.setdefault(group, set()).add(note)
    return {k for k in keys if any(shared.get(group, set()) - {note} for group, note in notes(k))}


def list_models(source: str, downloaded_only: bool = True, user=None) -> List[dict]:
    """Liste des modèles d'une source (dicts to_dict — description courte/longue + vram), ceux
    que `user` voit (cf. `select_model`)."""
    from ..models import AIModel
    from wama.common.sandbox import declaring_app
    qs = AIModel.objects.catalogue_visible_to(user).filter(source=declaring_app(source),
                                                           is_available=True)
    if downloaded_only:
        qs = qs.filter(is_downloaded=True)
    return [m.to_dict() for m in qs]


def matches_inputs(model, available_inputs=None, task: Optional[str] = None,
                   consumes=None) -> bool:
    """
    Ce modèle est-il utilisable avec les entrées dont on dispose ? (appariement entrée↔modèle)

    VOCABULAIRE CANONIQUE UNIQUEMENT (`common/utils/model_capabilities.CANONICAL_CAPABILITIES`) :
    `task`, `inputs_required`, `inputs_optional`, avec des ids d'`INPUT_TYPES`. Ne jamais
    inventer de drapeau ad hoc (`t2v`, `i2v`, `video`…) : c'est le vocabulaire hétérogène que
    `model_capabilities.py` a été écrit pour supprimer, et `INPUT_MODEL_MATCHING.md` en fait la
    règle — un modèle DÉCLARE ce qu'il consomme, personne ne le devine.

    Deux questions DISTINCTES, et il faut souvent les deux :
      - `available_inputs` — FAISABILITÉ : ses entrées requises sont-elles toutes disponibles ?
      - `consumes`        — UTILITÉ : consomme-t-il vraiment l'entrée que je lui donne
                            (en requise OU en optionnelle) ?

    Sans `consumes`, « j'ai une image à animer » retiendrait aussi un modèle texte→vidéo pur :
    ses entrées requises sont satisfaites… mais il IGNORERAIT l'image. Avec `consumes`, un
    modèle qui sait faire les deux (LTX : image en optionnelle) reste éligible, là où filtrer
    sur `task='image-to-video'` l'aurait écarté à tort au profit d'un modèle plus lourd.

    Extrait de `composer/utils/auto_model.py` (1er adopteur, 2026-07-21), qui portait cette
    logique en propre — c'est elle qui doit servir à TOUTES les apps.
    """
    from ..models import does_task, task_inputs
    caps = getattr(model, 'capabilities', None) or {}
    # Une tâche DEMANDÉE exige une tâche DÉCLARÉE (2026-10-07). Jusque-là un modèle sans tâche
    # passait ce filtre — toléré quand les capacités étaient peu peuplées (07/30) ; mesuré le
    # 2026-10-07 : 255 modèles sur 259 déclarent leur tâche, et les 4 autres (installations du
    # model manager aux capacités vides) entraient dans des selects par TÂCHE — un diariseur
    # (`pyannote`) proposé comme moteur d'amélioration audio. Un modèle qui ne déclare rien
    # n'est proposé pour rien : on ne devine pas ce qu'il sait faire.
    # DÉCLARÉE, principale OU secondaire (`capabilities['tasks']`, 2026-12-18, décision de Fabien :
    # un modèle se classe dans chacune des tâches qu'il sait faire) — et ses entrées sont alors
    # celles de la tâche demandée (`task_inputs`) : il la fait par son contrat.
    if task and not does_task(caps, task):
        return False
    required, optional = (set(x) for x in task_inputs(caps, task or ''))
    if consumes and not set(consumes).issubset(required | optional):
        return False
    if available_inputs is None:
        return True
    return required.issubset(set(available_inputs))


def full_gpu_budget_gb(headroom_gb: float = 4.0) -> Optional[float]:
    """
    Budget VRAM au-delà duquel un modèle imposerait de l'offload CPU.

    ⚠️ N'ajoute qu'UNE chose au comportement par défaut : la MARGE. `select_model` prend déjà
    la VRAM libre comme budget quand `vram_budget_gb` est omis — il répond donc « ça rentre »,
    pas « ça tourne sans offload ». Or `MemoryManager.get_memory_strategy()` bascule en
    MODEL_OFFLOAD dès qu'il ne reste pas cette marge pour les activations : viser le budget
    brut, c'est viser un offload évitable. Même valeur des deux côtés, sinon les deux couches
    se contredisent.

    Réutilise `get_free_vram_gb()` — la MÊME source que le budget par défaut de `select_model`,
    pour qu'un tirage avec et sans marge parlent de la même VRAM.
    """
    free = get_free_vram_gb()
    return max(0.0, free - headroom_gb) if free else None


def select_model_id(source: Optional[str] = None, requires=None,
                    requested: Optional[str] = None,
                    fallback: Optional[str] = None, avoid_offload: bool = True,
                    modality: Optional[str] = None, task: Optional[str] = None,
                    available_inputs=None, consumes=None, **kwargs) -> Optional[str]:
    """
    Tirage d'un modèle pour une app, rendu comme un `model_id` nu (sans le préfixe "source:").

    GÉNÉRIQUE — aucune modalité, aucun type de média, aucun nom d'app ici : une app déclare sa
    capacité au manifeste et passe la chaîne correspondante dans `requires`.

    Args:
        requested:     choix explicite de l'utilisateur, respecté TEL QUEL (même s'il impose
                       un offload : c'est alors un choix assumé, pas une surprise).
        fallback:      rendu si le catalogue ne propose rien (première install, sync jamais
                       lancé, model_manager indisponible).
        avoid_offload: ne tirer que parmi les modèles qui tiennent entièrement sur le GPU.
    """
    if requested and requested not in ('', 'auto'):
        return requested
    try:
        # Le filtrage canonique (modalité / tâche / entrées disponibles) passe par la même
        # brique de listage que l'UI : une seule route, un seul vocabulaire.
        cand = kwargs.pop('candidates', None)
        # `source=None` : tirage PAR CAPACITÉ, sans nommer d'app (assistant, studio,
        # passerelles). On borne alors par la CATÉGORIE, dérivée de la tâche — mesuré le
        # 2026-08-31 : `model_type='speech'` SEUL rend `vibevoice-asr` (reconnaissance) ou
        # `deepfilternet` (débruitage) pour une demande de SYNTHÈSE, car la catégorie
        # `speech` les contient tous. Catégorie ET tâche : l'une sans l'autre se trompe,
        # dans les deux sens (les capacités seules laissaient passer un modèle de vision).
        if not source:
            mt = kwargs.get('model_type')
            if not mt and task:
                # ⚠ Même table que `get_registry_models` depuis le 2026-09-19 : cette ligne
                # lisait `prospector._TASK_MODEL_TYPE` pendant que le listage lisait
                # `models.model_type_for_task` — deux tables pour un seul fait, dans la MÊME
                # brique. Elles ne se contredisaient pas (mesuré), mais la table de la
                # prospection ignorait 20 de nos tâches : la borne par catégorie ne
                # s'activait pas pour elles.
                # PLUSIEURS tâches (2026-10-14) : la règle du listage, `model_type_for_tasks`.
                from ..models import model_type_for_tasks
                mt = model_type_for_tasks(task)
            if mt:
                kwargs['model_type'] = mt
        if modality or task or consumes or available_inputs is not None:
            # Par capacité, le listage est STRICT (2026-12-28) : une photo à mettre en volume, aucun
            # modèle de la tâche pour la lire → un modèle de PROFONDEUR tiré à la place (même
            # catégorie, « vision »).
            ids = [d['id'] for d in get_registry_models(
                source, modality=modality, task=task, strict=not source,
                available_inputs=available_inputs, consumes=consumes,
                model_type=kwargs.get('model_type'),
                cloud_keys=kwargs.get('cloud_keys'), user=kwargs.get('user'))[1]]
            cand = [i for i in cand if i in ids] if cand else ids
            if not source and not kwargs.get('model_type') and task and cand:
                # SANS catégorie (deux tâches de deux catégories, ou une tâche que nous ne savons pas
                # classer), la liste de secours NON filtrée du listage (« dégrader la précision, jamais
                # la disponibilité ») ouvrirait tout le parc : un select peut s'en contenter, pas un
                # tirage qui va CHARGER le modèle. On ne garde que les modèles qui déclarent l'une des
                # tâches (2026-12-05, revérification).
                # Déclarées en principale OU en secondaire (`task_q`, 2026-12-18).
                from ..models import AIModel, task_q
                declared = set(AIModel.objects.filter(task_q(task), model_key__in=cand)
                               .values_list('model_key', flat=True))
                cand = [i for i in cand if i in declared]
            # ⚠ AUCUN candidat après filtrage = AUCUN modèle ne convient → le REPLI (2026-09-30).
            # Passée telle quelle, la liste vide valait « aucune restriction » pour
            # `select_model` (`if candidates:`) : le tirage piochait N'IMPORTE quel modèle de
            # l'app. Mesuré sur l'avatarizer : entrées que rien n'accepte → `musetalk-v1.0`.
            if not cand:
                logger.info("[Select] %s : aucun modèle n'accepte ces entrées (%s) → repli %s",
                            source, available_inputs, fallback)
                return fallback
            # Sans source, `get_registry_models` rend déjà des clés ENTIÈRES : ne pas
            # préfixer (on fabriquerait « None:kokoro »).
            if source:
                cand = [f'{source}:{i}' for i in cand]
        # Un appelant peut nommer SON budget : le choix d'un modèle à INSTALLER se juge sur la carte,
        # pas sur la VRAM libre du moment (2026-12-04, les besoins d'une app).
        kwargs.setdefault('vram_budget_gb', full_gpu_budget_gb() if avoid_offload else None)
        chosen = select_model(
            source=source,
            requires=requires,
            candidates=cand,
            # La TÂCHE suit (2026-12-18) : un modèle qui l'exerce en SECONDAIRE n'entre au tirage
            # automatique qu'avec une note pour elle (`select_model`, `_secondary_task_readings`).
            task=task,
            **kwargs,
        )
    except Exception as exc:
        logger.debug("[Select] %s : tirage indisponible (%s) → repli %s", source, exc, fallback)
        return fallback
    if chosen is None:
        logger.info("[Select] %s : aucun modèle %s ne tient dans le budget GPU → repli %s "
                    "(offload probable)", source, requires or '', fallback)
        return fallback
    logger.info("[Select] %s %s → %s (%s Go)",
                source, requires or '', chosen.model_id, chosen.vram_gb)
    # Le RETOUR suit le même espace de clés que la REQUÊTE — la règle que
    # `get_registry_models` applique déjà, et qui manquait ici (mesuré 2026-09-01).
    #
    # `source` nommé  → id NU (`bark`) : l'appelant connaît la source, il l'a nommée, et ses
    #                   valeurs stockées sont historiquement nues (imager, composer).
    # `source=None`   → clé ENTIÈRE (`synthesizer:bark`) : la requête a traversé TOUS les
    #                   producteurs, donc le suffixe seul ne désigne plus personne. Deux
    #                   producteurs peuvent porter le même — c'est exactement la raison pour
    #                   laquelle `get_registry_models` rend la clé entière dans ce mode.
    #
    # ⚠ Sans cette symétrie, un tirage AUTOMATIQUE par capacité rendait `'bark'` là où l'app
    # stocke et sait router `'synthesizer:bark'` : option introuvable dans le select, chip
    # affichant la clé brute, capacités non résolues. Le tirage aurait « marché » en rendant
    # une valeur que plus rien en aval ne reconnaît.
    return chosen.model_id if source else chosen.model_key


def install_offer(row) -> Optional[dict]:
    """`{key, name, size_gb}` d'un modèle ABSENT que la route sait installer (`is_installable`, la
    règle de `request_install`), None sinon. Un modèle Ollama RETIRÉ ne revient que par sa proposition
    (`returns_by_proposal`) : `by_proposal`, le menu le dit au lieu de laisser un choix que le tour ou
    la tâche refuserait. `size_gb` : la taille RELEVÉE, None tant qu'elle ne l'est
    pas — une liste n'interroge pas le réseau, la modale d'installation la mesure
    (`model_installer.pull_estimate`)."""
    if row.is_downloaded or row.is_proposed:
        return None
    from .model_installer import returns_by_proposal
    by_proposal = returns_by_proposal(row)
    if not by_proposal and not row.is_installable:
        return None
    from wama.common.utils.model_readiness import SIZE_MENTION_THRESHOLD_GB
    size = float(row.disk_gb or 0)
    return {'key': row.model_key, 'name': row.name,
            'size_gb': round(size, 1) if size >= SIZE_MENTION_THRESHOLD_GB else None,
            **({'by_proposal': True} if by_proposal else {})}


def get_registry_models(source: Optional[str] = None, allowed_ids=None,
                        downloaded_only: bool = False,
                        requires=None, modality: Optional[str] = None,
                        task: Optional[str] = None, available_inputs=None, consumes=None,
                        model_type: Optional[str] = None, cloud_keys=None, user=None,
                        strict: bool = False):
    """
    (choices, info) pour le <select> d'une app, PILOTÉ par le registre AIModel (verrou n°1).

    `cloud_keys` : modèles DISTANTS autorisés (même contrat que `select_model`) — sans elle,
    aucun modèle distant n'est listé, comme avant le verrou levé.
    `user` : le compte qui regarde — seuls les modèles qu'il voit sont listés (même contrat que
    `select_model`, `ROADMAP §29` étape 3).
    `strict` (2026-12-28) : rien ne convient → une liste VIDE, jamais la liste non filtrée. Un menu
    s'accommode de la seconde ; un tirage (`select_model_id`) va CHARGER ce qu'on lui rend.

    - choices : [(model_id, nom)]  — model_id = model_key sans le préfixe "source:"
    - info    : [{id, name, description, vram, capabilities, downloaded}]

    ⚠ `source=None` (2026-08-31, route F4b) : requête PAR CAPACITÉ SEULE, tous producteurs
    confondus. C'est le mode qui rend les PASSERELLES gratuites — une surface qui n'est pas
    une app (vocalisation de l'assistant, nœud studio, appel du converter vers l'enhancer)
    demande « ce qui sait faire X », pas « ce que l'app Y déclare ». `AIModel.source` est
    mono-valué : y ancrer les options rebâtit une cloison entre surfaces qui partagent le
    même parc (l'avatarizer emprunte déjà les moteurs TTS du synthesizer).
    Dans ce mode, l'`id` rendu est le `model_key` ENTIER : sans préfixe de source, deux
    producteurs pourraient porter le même suffixe et l'appelant ne saurait plus qui il vise.

    `allowed_ids` (optionnel) : restreint aux modèles que le backend sait CHARGER — sécurité,
    on ne propose jamais un modèle non chargeable. Retourne ([], []) si le registre n'a rien
    pour cette source → l'appelant doit alors faire un repli sur sa liste backend.

    Filtres de capacité, tous en VOCABULAIRE CANONIQUE (cf. `INPUT_MODEL_MATCHING.md`) :
      - `modality`        : 'image' | 'video' | 'audio' | … (appartenance à `modalities`)
      - `task`            : 'text-to-image', 'image-to-video', … (format HF) — ou PLUSIEURS
                            (liste, ou chaîne « a,b ») : le domaine d'un select peut réunir des
                            tâches voisines (anonymizer : détection ET segmentation, 2026-09-27)
      - `available_inputs`: ids d'`INPUT_TYPES` dont on dispose → ne garde que les modèles
                            dont les `inputs_required` sont satisfaites
      - `requires`        : drapeaux booléens `supports_*` (usage historique)

    Une app NOMME ce dont elle dispose ; elle n'écrit aucun filtre par type de média, et
    aucune fonction ne porte de modalité dans son nom.
    """
    from ..models import AIModel, canonical_task
    # Le catalogue parle NOTRE vocabulaire de tâches ; l'appelant (manifeste, prospection,
    # UI) parle parfois celui de HuggingFace. On traduit AVANT de comparer — sans quoi la
    # requête ne trouve rien et le repli ci-dessous sert toute la catégorie, en silence.
    tasks = ([x.strip() for x in task.split(',') if x.strip()] if isinstance(task, str)
             else [x for x in (task or ()) if x])
    tasks = [canonical_task(x) for x in tasks]
    # Une seule tâche garde EXACTEMENT le chemin d'avant (inférence de catégorie, filtre de
    # `matches_inputs`) ; plusieurs se filtrent ci-dessous, chacune gardant son ancrage.
    task = tasks[0] if len(tasks) == 1 else None
    qs = AIModel.objects.catalogue_visible_to(user).filter(is_available=True)
    from django.db.models import Q
    from ..models import EXECUTION_CLOUD, EXECUTION_LOCAL
    if cloud_keys:
        qs = qs.filter(Q(execution=EXECUTION_LOCAL) | Q(model_key__in=list(cloud_keys)))
    else:
        qs = qs.exclude(execution=EXECUTION_CLOUD)
    # ⚠ Un `model_type` EXPLICITE borne le domaine dans les DEUX modes (2026-09-08). Il ne
    # jouait que dans la branche sans `source` : un appelant qui combinait les deux — ce que
    # l'endpoint `api/models/options/` documente pourtant comme deux paramètres de domaine —
    # le voyait IGNORÉ EN SILENCE. Mesuré sur l'enhancer : `{source: 'enhancer',
    # model_type: 'upscaling'}` rendait ses **9** modèles, les 2 moteurs audio compris — un
    # select d'upscaling aurait proposé un débruiteur de voix. *Un filtre ignoré ne rend pas
    # une erreur : il rend une liste qui a l'air juste.*
    # L'INFÉRENCE `task` → `model_type`, elle, reste réservée au mode SANS source : là-bas
    # elle est l'ancrage de catégorie qui rend le permissif sûr ; ici la source ancre déjà.
    if model_type:
        qs = qs.filter(_category_anchor(model_type, tasks))
    if source:
        from wama.common.sandbox import declaring_app
        qs = qs.filter(source=declaring_app(source))   # une jumelle : les modèles de sa source
    else:
        # Une requête par capacité ne doit jamais rendre un CANDIDAT de prospection : il n'a
        # pas de poids sur le disque (`is_proposed` = proposé, pas installé).
        qs = qs.filter(is_proposed=False)
        # ⚠ ANCRAGE PAR CATÉGORIE (recadrage Fabien, 2026-08-31) — la pièce que j'avais
        # ratée. `model_type` est la TAXONOMIE du catalogue : renseignée sur **101/101**
        # modèles (mesuré), y compris ceux qu'aucune app ne déclare. Elle ne se DEVINE pas :
        # elle vient de la SOURCE elle-même — `pipeline_tag` du dépôt HF ou capacité déclarée
        # au registre Ollama — traduite par `model_type_for_task` ; c'est cette même réponse qui
        # décide ensuite du dossier d'installation, que le balayage générique relit. Le
        # dossier est donc le dernier maillon d'une chaîne qui commence chez l'éditeur, pas
        # une déduction de rangement. Sans elle, la requête ne s'appuyait que sur
        # `capabilities.task` — or
        # `matches_inputs` est PERMISSIF par choix (un modèle qui ne déclare rien n'est
        # jamais exclu) : `LocateAnything-3B` (`model_type='vision'`, `capabilities={}`)
        # remontait donc dans une demande `text-to-speech`.
        # La catégorie est le filtre GROSSIER et toujours vrai ; les capacités affinent.
        # Ensemble, ils rendent le permissif SÛR : un modèle fraîchement installé, pas
        # encore décrit finement, reste proposable DANS SA CATÉGORIE — jamais ailleurs.
        mt = model_type
        if not mt and len(tasks) > 1:
            from ..models import model_type_for_tasks
            mt = model_type_for_tasks(','.join(tasks))
        if not mt and task:
            # Table task → model_type DÉJÀ écrite pour la prospection : on la réutilise,
            # on n'en invente pas une seconde. Elle est indexée sur les tags HF : on y
            # entre donc par la PROJECTION de notre tâche (`TASK_TO_PLATFORM_TAGS`),
            # jamais par notre valeur brute — sinon `transcription` n'y trouve rien.
            # Table DIRECTE (notre tâche → notre catégorie). L'aller-retour par le tag
            # HuggingFace ne pouvait pas répondre pour les 4 tâches qui n'en ont pas
            # (`lip-sync`, `text-to-music`, `text-to-audio`, `obb`) : elles perdaient leur
            # ancrage de catégorie, donc la garde contre un modèle d'une autre famille.
            from ..models import model_type_for_task
            mt = model_type_for_task(task)
        if mt:
            # La catégorie, ou la tâche DÉCLARÉE (`_category_anchor`, 2026-12-18).
            qs = qs.filter(_category_anchor(mt, tasks))
    if downloaded_only:
        qs = qs.filter(Q(is_downloaded=True) | Q(execution=EXECUTION_CLOUD))
    qs = qs.order_by('-vram_gb', 'name')
    from ..models import does_task
    models = [m for m in qs
              if (len(tasks) < 2 or any(does_task(m.capabilities, t) for t in tasks))
              and _supports(m, requires, None)
              and (modality is None or modality in ((m.capabilities or {}).get('modalities') or []))
              and matches_inputs(m, available_inputs, task, consumes)]
    if (not strict and not models
            and (requires or modality or tasks or consumes or available_inputs is not None)):
        # Le catalogue n'a pas (encore) les capacités — typiquement avant le premier
        # `sync_models` qui suit un enrichissement de l'ingest. On sert la liste NON filtrée
        # plutôt qu'un <select> vide : dégrader la précision, jamais la disponibilité.
        logger.info("[Registry] %s : aucun modèle ne correspond (requires=%s modality=%s "
                    "task=%s inputs=%s) → liste non filtrée (un sync_models peuplera les "
                    "capacités)", source, requires, modality, task, available_inputs)
        models = list(qs)
    choices, info = [], []
    for m in models:
        # Sans source déclarée, la clé ENTIÈRE est l'identité (cf. docstring) ; avec une
        # source, on garde le suffixe — c'est ce que les selects d'app portent déjà.
        mid = (m.model_key if not source
               else (m.model_key.split(':', 1)[1] if ':' in m.model_key else m.model_key))
        if allowed_ids is not None and mid not in allowed_ids:
            continue
        choices.append((mid, m.name))
        # `backend_missing` : raison si le modèle est POSITIVEMENT inlançable (grisage
        # automatique 02/09) — le select l'AFFICHE grisé avec la raison, la sélection
        # l'exclut ; '' sinon. Relu à chaque appel (ré-autorisation automatique).
        try:
            from wama.common.backends.manager import backend_missing
            sans_backend = backend_missing(m) or ''
        except Exception:
            sans_backend = ''
        from .model_quality import declared_defect
        info.append({
            'id': mid,
            'name': m.name,
            # Aptitudes DÉRIVÉES (cf. `abilities_of`) : un select les affiche s'il le déclare.
            'abilities': abilities_of(m),
            # DISTANT ou LOCAL : « à télécharger » n'a de sens que pour des poids locaux.
            'execution': m.execution,
            # Coût du MODÈLE (2026-10-10) : l'intitulé de groupe du sélecteur le dit.
            'cost_tier': m.cost_tier,
            'description': m.description_short or m.description or '',
            'vram': f"{int(m.vram_gb)}GB" if m.vram_gb else '',
            'capabilities': m.capabilities or {},
            'downloaded': m.is_downloaded,
            # Absent, et la ROUTE sait l'installer (2026-12-26) : sa clé ENTIÈRE et sa taille connue —
            # le select pose la question au moment du choix (`install_offer`). None sinon.
            'install': (install_offer(m) if m.execution != EXECUTION_CLOUD else None),
            'backend_missing': sans_backend,
            # (libellé court, raison) d'un défaut MESURÉ et validé, None sinon : grisé comme le
            # sans-backend, avec SA raison (`model_quality.declared_defect`, 2026-10-28).
            'defect': declared_defect(m),
        })
    return choices, info


def describe_model(model_key: str, tier: str = 'short') -> str:
    """Description d'un modèle. tier='short' → une ligne (fallback long) ; 'long' → paragraphe."""
    from ..models import AIModel
    m = AIModel.objects.filter(model_key=model_key).first()
    if not m:
        return ''
    if tier == 'long':
        return m.description or m.description_short or ''
    return m.description_short or m.description or ''
