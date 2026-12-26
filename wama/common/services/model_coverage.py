"""
Couverture multi-modèles : quelle COMBINAISON de modèles couvre un ensemble de classes.

POURQUOI CETTE BRIQUE EXISTE. `model_manager.select_model()` choisit **un** modèle. Certaines
tâches en exigent **plusieurs** : flouter « visage + plaque + voiture » demande un modèle
spécialisé visage, un spécialisé plaque et un COCO générique — aucun ne couvre les trois.
C'est un problème de RECOUVREMENT, que `select_model()` ne peut structurellement pas résoudre.

Cette logique existait, enfouie dans `anonymizer/utils/model_selector.py` (1 139 lignes), mêlée à
une découverte disque parallèle au catalogue. En la prenant pour un simple doublon de
`select_model()`, on l'aurait supprimée avec le reste — et perdu une capacité réelle. Elle est
ici pour être RÉUTILISÉE : cam_analyzer (plusieurs types d'objets), face_analyzer, une future
détection open-vocab en ont le même besoin.

CE QUI RESTE À L'APP : ses ARBITRAGES MÉTIER — la stratégie (`specialisation` : deux détecteurs
dédiés plutôt qu'un 2-en-1, décision Fabien 12/08), les tâches admises, le budget. Ils se
DÉCLARENT en paramètres, jamais par un `if app == …` ici.
⚠ La phrase qui vivait ici — « précision 100 → préférer la segmentation et les gros modèles est
une décision de l'anonymizer, elle ne se code pas dans la brique » — est CADUQUE depuis la
décision de Fabien du 15/09 (chantier C) : cette déclinaison du curseur commun est une règle
VISION, pas une règle d'app, et la brique la porte (`size_for_intent`, `segmentation_for_intent`,
`couvrir_classes(quality_intent=)`) pour l'anonymizer comme pour la future app Detector. Les deux
préférences explicites restent acceptées et priment.

SOURCE UNIQUE : le catalogue `AIModel` et ses `capabilities['classes']` — renseignées pour 46
des 48 modèles vision (mesuré le 2026-08-04). Aucun scan disque : c'est précisément la
découverte parallèle qu'on élimine.
"""
from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass

logger = logging.getLogger(__name__)


def normaliser_classe(nom: str) -> str:
    """
    'License_Plate' → 'license plate' · 'FACE' → 'face'.

    Les vocabulaires de classes viennent de fichiers de poids hétérogènes (YOLO, ONNX, COCO) :
    séparateurs et casse varient d'un modèle à l'autre. Comparer les libellés bruts fait rater
    des correspondances évidentes.
    """
    return re.sub(r'[_\-]+', ' ', (nom or '').strip().lower())


def _classes_du_modele(m) -> set:
    return {normaliser_classe(c) for c in ((m.capabilities or {}).get('classes') or []) if c}


# Un même objet se nomme différemment d'un jeu de poids à l'autre : 'plate' ici, 'license_plate'
# là. Normaliser les séparateurs ne suffit pas — ce sont des mots distincts. Cette table vient de
# `anonymizer/utils/model_selector.py::CLASS_ALIASES`, où elle rendait déjà ce service ; elle
# monte ici pour que TOUT appelant de la couverture en bénéficie. Écrite en forme NORMALISÉE
# (espaces, minuscules), sinon la comparaison la manque.
#: Chaque groupe commence par son nom CANONIQUE (`canonical_class`) — celui qu'une card montre et
#: qu'une sélection compare. `human face` (2026-11-24) : le concept qu'écrit la pipeline de prompts
#: pour une description (skill `anonymizer-detection`) ; mesuré le même jour, une même app
#: montrait `face` (mode Classes, card #1436) et `human face` (mode Description, #1293).
_ALIAS_CLASSES = (
    ('license plate', 'plate', 'licenseplate', 'number plate', 'license plates'),
    ('face', 'faces', 'human face', 'human faces'),
)


def formes_equivalentes(nom: str) -> set:
    """
    Toutes les écritures normalisées équivalentes à `nom` (lui-même si aucun alias connu).

    PUBLIQUE parce que l'appariement ne s'arrête pas à la sélection : `couvrir_classes` rend les
    classes dans le vocabulaire de L'APPELANT (`plate`), alors que le modèle retenu peut les
    nommer autrement (`license_plate` chez morsetechlab). Le moteur qui exécute ensuite doit
    donc refaire la correspondance — sans elle il ne trouve aucun index de classe et **ignore
    le modèle en silence** (constaté le 2026-08-13 en testant le pipeline multi-modèles).
    """
    n = normaliser_classe(nom)
    for groupe in _ALIAS_CLASSES:
        if n in groupe:
            return set(groupe)
    return {n}


def canonical_class(name: str) -> str:
    """Le nom COMMUN d'une classe, quelle que soit son écriture : celui de son groupe d'alias
    (`License_Plate`, `plate` → `license plate` ; `human face` → `face`), sinon sa forme
    normalisée. Ce que montre une card (ce qui a été trouvé) et ce que compare une sélection
    (« ce qu'on floute ») — un modèle à classes et un modèle à description y parlent pareil."""
    n = normaliser_classe(name)
    for group in _ALIAS_CLASSES:
        if n in group:
            return group[0]
    return n


#: Le nom AFFICHÉ d'une classe de détection, sous son nom COMMUN (`canonical_class`, 2026-12-03 : on
#: choisissait « Person » et « Car » dans une interface en français). Les valeurs gardées sur les
#: éléments restent les noms des modèles — c'est l'affichage qui se traduit, jamais la donnée. Les
#: classes de COCO et les deux cibles de confidentialité ; une classe absente se lit telle quelle.
CLASS_LABELS = {
    'face': 'Visage', 'license plate': 'Plaque d’immatriculation',
    'person': 'Personne', 'bicycle': 'Vélo', 'car': 'Voiture', 'motorcycle': 'Moto',
    'airplane': 'Avion', 'bus': 'Bus', 'train': 'Train', 'truck': 'Camion', 'boat': 'Bateau',
    'traffic light': 'Feu de circulation', 'fire hydrant': 'Borne d’incendie',
    'stop sign': 'Panneau stop', 'parking meter': 'Parcmètre', 'bench': 'Banc', 'bird': 'Oiseau',
    'cat': 'Chat', 'dog': 'Chien', 'horse': 'Cheval', 'sheep': 'Mouton', 'cow': 'Vache',
    'elephant': 'Éléphant', 'bear': 'Ours', 'zebra': 'Zèbre', 'giraffe': 'Girafe',
    'backpack': 'Sac à dos', 'umbrella': 'Parapluie', 'handbag': 'Sac à main', 'tie': 'Cravate',
    'suitcase': 'Valise', 'frisbee': 'Frisbee', 'skis': 'Skis', 'snowboard': 'Snowboard',
    'sports ball': 'Ballon', 'kite': 'Cerf-volant', 'baseball bat': 'Batte de baseball',
    'baseball glove': 'Gant de baseball', 'skateboard': 'Skateboard', 'surfboard': 'Planche de surf',
    'tennis racket': 'Raquette de tennis', 'bottle': 'Bouteille', 'wine glass': 'Verre à vin',
    'cup': 'Tasse', 'fork': 'Fourchette', 'knife': 'Couteau', 'spoon': 'Cuillère', 'bowl': 'Bol',
    'banana': 'Banane', 'apple': 'Pomme', 'sandwich': 'Sandwich', 'orange': 'Orange',
    'broccoli': 'Brocoli', 'carrot': 'Carotte', 'hot dog': 'Hot-dog', 'pizza': 'Pizza',
    'donut': 'Beignet', 'cake': 'Gâteau', 'chair': 'Chaise', 'couch': 'Canapé',
    'potted plant': 'Plante en pot', 'bed': 'Lit', 'dining table': 'Table', 'toilet': 'Toilettes',
    'tv': 'Télévision', 'laptop': 'Ordinateur portable', 'mouse': 'Souris', 'remote': 'Télécommande',
    'keyboard': 'Clavier', 'cell phone': 'Téléphone', 'microwave': 'Micro-ondes', 'oven': 'Four',
    'toaster': 'Grille-pain', 'sink': 'Évier', 'refrigerator': 'Réfrigérateur', 'book': 'Livre',
    'clock': 'Horloge', 'vase': 'Vase', 'scissors': 'Ciseaux', 'teddy bear': 'Ours en peluche',
    'hair drier': 'Sèche-cheveux', 'toothbrush': 'Brosse à dents',
}


def class_label(name: str) -> str:
    """Le nom AFFICHÉ d'une classe (`CLASS_LABELS`), quelle que soit son écriture (`License_Plate`,
    `plate`, `human face`) — elle-même quand rien ne la traduit."""
    return CLASS_LABELS.get(canonical_class(name)) or str(name or '')


def canonical_names() -> dict:
    """`{écriture normalisée: nom commun}` de chaque groupe d'alias — la table que lit un dessin
    dans le navigateur pour ranger une détection sous sa classe (`detections.threshold_payload`,
    2026-11-25) ; une écriture absente est son propre nom une fois normalisée."""
    return {form: group[0] for group in _ALIAS_CLASSES for form in group}


@dataclass(frozen=True)
class ObjectFamily:
    """Une FAMILLE d'objets : des classes de détection rangées sous un même nom (« Véhicules »)."""
    key: str
    label: str
    #: Classe Font Awesome (`fa-car`).
    icon: str
    #: Les classes de la famille, sous leur nom COMMUN (`canonical_class`).
    classes: tuple
    description: str = ''

    def to_dict(self) -> dict:
        found = asdict(self)
        found['classes'] = list(self.classes)
        return found


#: Les FAMILLES d'objets de la vision (2026-12-26, Fabien : « les familles d'objets ont du sens pour
#: tout ce qui touche à la computer vision (anonymizer, Detector, etc.) ») — UNE déclaration, sur les
#: noms communs des classes ; une classe absente n'a pas de famille. Les clés `four_wheel`,
#: `two_wheel` et `person` sont celles que le suivi du cam_analyzer gardait déjà
#: (`multicam_tracker.CLASS_FAMILY`, qui s'en dérive) : rien de ce qui est stocké ne change de nom.
#: Lue par les surcouches (`utils/overlay_layers.py` : ce qu'on montre, famille par famille).
OBJECT_FAMILIES = (
    ObjectFamily('four_wheel', 'Véhicules', 'fa-car', ('car', 'truck', 'bus'),
                 'Voitures, camions et bus.'),
    ObjectFamily('two_wheel', 'Deux-roues', 'fa-motorcycle', ('motorcycle', 'bicycle'),
                 'Motos et vélos.'),
    ObjectFamily('person', 'Personnes', 'fa-person-walking', ('person',), 'Piétons et passagers.'),
    ObjectFamily('animal', 'Animaux', 'fa-paw',
                 ('bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra',
                  'giraffe')),
    ObjectFamily('face', 'Visages', 'fa-face-smile', ('face',)),
    ObjectFamily('license_plate', 'Plaques', 'fa-id-card', ('license plate',),
                 "Plaques d'immatriculation."),
    # Les noms qu'un marquage reçoit d'un modèle qui lit une description (SAM3) : la consigne étant
    # libre, un lecteur qui sait qu'il tient un marquage dit la famille sans passer par ce nom.
    ObjectFamily('road_marking', 'Marquages au sol', 'fa-road',
                 ('road marking', 'crossing', 'crosswalk', 'pedestrian crossing', 'zebra crossing',
                  'stop line', 'lane line', 'center line', 'shark teeth'),
                 "Passages piétons, lignes d'arrêt et de voie, dents de requin."),
)


def object_family(name: str):
    """La clé de la FAMILLE d'une classe, quelle que soit son écriture (`License_Plate` →
    `license_plate`) — None quand aucune famille ne la range."""
    common = canonical_class(name)
    return next((family.key for family in OBJECT_FAMILIES if common in family.classes), None)


def object_family_forms() -> dict:
    """`{écriture normalisée: famille}` — chaque classe d'une famille et ses alias, la table que lit
    un dessin dans le navigateur (`WamaOverlayLayers.familyOf`)."""
    return {form: family.key for family in OBJECT_FAMILIES for name in family.classes
            for form in formes_equivalentes(name)}


def reads_prompt(m) -> bool:
    """Le modèle LIT-IL une description (`inputs_required` porte `prompt` : SAM3, LocateAnything) ?
    Un tel modèle cherche n'importe quelle classe NOMMÉE — ce que la couverture ne sait pas dire
    d'après des classes déclarées. La règle que lisent le routeur de concepts
    (`detection_ensemble.route_concepts`) et les bancs de rappel (leurs candidats)."""
    caps = getattr(m, 'capabilities', None) or {}
    return 'prompt' in (caps.get('inputs_required') or [])


#: Nom historique conservé pour les appels internes de ce module.
_formes = formes_equivalentes


def _couvertes(m, voulues: set) -> set:
    """Sous-ensemble de `voulues` (libellés de l'APPELANT) que `m` sait détecter, alias compris."""
    dispo = _classes_du_modele(m)
    return {v for v in voulues if _formes(v) & dispo}


def classes_couvertes(m, voulues) -> set:
    """Accès PUBLIC à l'appariement d'alias : sous-ensemble de `voulues` (vocabulaire de
    l'APPELANT) que le modèle `m` (AIModel) sait détecter. Exposé le 2026-08-17 pour la meta
    UI de l'anonymizer (WamaModelCaps : griser les classes hors modèle) — l'appariement ne se
    réimplémente JAMAIS côté consommateur (leçon couvrir_classes)."""
    return _couvertes(m, set(voulues))


#: La taille se lit sur un TOKEN, jamais sur une lettre perdue dans le nom (`'n' in nom` est
#: vrai pour presque tout nom — mesuré le 2026-08-04, le critère devenait inerte et « Rapide »
#: retenait un modèle `l`). Deux conventions coexistent au catalogue, toutes deux issues des
#: tailles ultralytics :
_MOTIFS_TAILLE = (
    r'yolo\D*\d+([nsmlx])(?![a-z0-9])',   # yolo11l-seg.pt, yolov9s-face.pt, face_yolov8m-seg
    # `…-v1m.onnx` — convention des finetunes publiés hors nommage YOLO (morsetechlab).
    # Sans ce motif, les 5 modèles de plaques rendaient '' : la taille demandée était donc
    # SANS EFFET sur eux, et le départage retombait sur la VRAM — c'est-à-dire le plus gros
    # (v1x, 227 Mo) quelle que soit la précision demandée (constaté le 2026-08-12).
    r'v\d+([nsmlx])(?![a-z0-9])',
)


def _taille_du_nom(nom: str) -> str:
    """'yolo11l-seg.pt' → 'l' · 'license-plate-finetune-v1m.onnx' → 'm'. '' si indéterminable."""
    minuscule = (nom or '').lower()
    for motif in _MOTIFS_TAILLE:
        trouve = re.search(motif, minuscule)
        if trouve:
            return trouve.group(1)
    return ''


def size_of_name(name: str) -> str:
    """Accès PUBLIC à la lecture de taille (chantier C, 2026-09-20) : un appelant qui affiche ou
    compare des tailles lit la même règle que le départage — pas une seconde regex."""
    return _taille_du_nom(name)


# ── Déclinaison VISION du curseur commun (chantier C — décision Fabien du 15/09) ──────────
# « Le curseur de précision de l'anonymizer garde son fonctionnement mais REMONTE AU COMMUN avec
# sa spécificité VISION, réutilisable par d'autres apps (future app Detector…) ». Jusqu'ici la
# déclinaison vivait dans `anonymizer/utils/model_selector.py` (`get_model_size_from_precision`,
# `should_use_segmentation`) et cette brique ne recevait que ses deux résultats. Elle est ici
# telle quelle — mêmes seuils, même sens — et l'anonymizer l'APPELLE. ⚠ Ce sont bien des
# PRÉFÉRENCES (départage), jamais des filtres : la couverture ne dépend pas du curseur.
#: Cinq paliers = les cinq tailles ultralytics ; seuils du curseur 0-100 (inclusifs).
SIZE_STEPS = ((20, 'n'), (40, 's'), (60, 'm'), (80, 'l'))
SIZE_LARGEST = 'x'
#: À partir de ce cran, la segmentation (masques) est préférée aux boîtes.
SEGMENTATION_THRESHOLD = 50


def _intent_value(intent) -> int:
    from wama.common.utils.auto_model import read_quality_intent
    return read_quality_intent(intent)


def size_for_intent(intent) -> str:
    """Curseur 0-100 → taille préférée ('n' ≤ 20, 's' ≤ 40, 'm' ≤ 60, 'l' ≤ 80, sinon 'x')."""
    value = _intent_value(intent)
    for ceiling, size in SIZE_STEPS:
        if value <= ceiling:
            return size
    return SIZE_LARGEST


def segmentation_for_intent(intent) -> bool:
    """Curseur 0-100 → préférer la segmentation (≥ `SEGMENTATION_THRESHOLD`)."""
    return _intent_value(intent) >= SEGMENTATION_THRESHOLD


#: Stratégies de recouvrement. Ce n'est PAS un réglage cosmétique : les deux optimisent des
#: choses opposées, et le bon choix dépend du métier de l'appelant.
#:
#:   'couverture'    — le moins de modèles possible (recouvrement glouton). Chaque modèle en
#:                     moins est une passe de détection en moins : c'est le bon objectif quand
#:                     le coût domine.
#:   'specialisation'— le modèle le plus SPÉCIALISÉ par classe, quitte à en charger plusieurs.
#:                     Tant qu'aucune qualité n'est MESURÉE, le nombre de classes déclarées est
#:                     le seul proxy honnête de spécialisation : un détecteur de visages entraîné
#:                     sur des visages bat en pratique un modèle 2-en-1 (constaté par Fabien, et
#:                     mesuré le 2026-08-12 — sur une foule, le détecteur dédié trouve 307
#:                     visages là où le modèle « visages+plaques » en trouve 4).
#:                     ⚠ Proxy, pas vérité : à remplacer par la qualité mesurée dès qu'elle existe.
STRATEGIES = ('couverture', 'specialisation')


# ── Mesure INTERNE par classe (2026-10-10) ─────────────────────────────────────────────────
# Le banc de rappel (`model_manager/services/bench.py`, protocole `detect-recall`) range une
# ligne `ResultEvaluation` par modèle mesuré : le TAUX D'OBJETS MANQUÉS d'une classe, plus bas
# est mieux. L'agrégation est celle de toute mesure interne (`internal_quality.internal_scores`)
# — une seule définition, lue ici sans rien écrire au catalogue.

#: Préfixe de la métrique ; la classe suit, sous sa forme de groupe d'alias.
MISS_METRIC_PREFIX = 'miss_'


def miss_metric(cls: str) -> str:
    """La métrique de taux manqué pour `cls` — `plate` et `license_plate` en partagent une."""
    forms = sorted(formes_equivalentes(cls))
    return MISS_METRIC_PREFIX + (forms[0] if forms else normaliser_classe(cls)).replace(' ', '_')


def class_family(cls: str) -> str:
    """La FAMILLE d'items sous laquelle se range la mesure d'une classe : son nom commun
    (`canonical_class` — `plate` et `License_Plate` → `license plate`). C'est par elle que la cascade
    commune lit la mesure d'une classe (`model_selector._quality_ladder(family=…)`, décision de
    Fabien du 2026-12-23 : l'Anonymizer sur la cascade commune, la classe comme famille)."""
    return canonical_class(cls)


def class_measure_detail(cls: str, item: str, errors, length) -> dict:
    """Ce qu'une mesure de détection range pour être lue PAR CLASSE (2026-12-23) : ses items et leurs
    comptes (`internal_quality.PER_ITEM_KEY`, `{item: [manqués, objets]}`) et la famille qui les range
    (`FAMILIES_KEY`, `class_family`) — le chemin des familles de toute mesure interne (le banc de
    lecture, `bench.page_families` ; le banc de code). Une ligne d'UNE classe ne compte alors que
    pour sa classe (`internal_quality.sole_family`). Écrit par les bancs de rappel, rejoué sur les
    lignes d'avant par la migration `model_manager/0038`, et par les tests qui en simulent."""
    from wama.model_manager.services.internal_quality import FAMILIES_KEY, PER_ITEM_KEY
    name = str(item or 'reference')
    return {PER_ITEM_KEY: {name: [errors, length]}, FAMILIES_KEY: {class_family(cls): [name]}}


def measured_recalls(candidates, cls: str) -> dict:
    """`{model_key: rappel}` des candidats que la mesure WAMA CLASSE pour `cls` — l'étage « mesure
    interne » de la cascade commune (`model_selector._quality_ladder`), la classe comme famille
    (`class_family`). Ses règles sont celles de toute app : au moins deux modèles mesurés sur les
    MÊMES références, et l'étage se juge sur le sous-ensemble qu'il couvre (« le modèle non mesuré
    perd sa place », `WAMA_QUALITE §0`). {} quand la mesure ne classe pas la classe.

    Remplace `measured_miss_rates` (2026-12-23), qui lisait la classe dans le NOM de la métrique et
    n'ordonnait une classe que si TOUS ses candidats étaient mesurés : une seconde lecture de la
    mesure interne, à côté de la cascade.

    Seule la mesure RANGÉE sous la classe compte (`ladder.restriction`) : faute d'une famille portée
    par deux modèles, la cascade retombe sur la mesure entière — une ligne non rangée (d'avant la
    migration `model_manager/0038`) d'une AUTRE classe classerait alors celle-ci (relecture du
    2026-12-23 : des détecteurs de plaques classés par leur rappel sur les visages)."""
    from wama.model_manager.services.model_selector import _quality_ladder
    pool = list(candidates)
    if len(pool) < 2:
        return {}
    family = class_family(cls)
    try:
        ladder = _quality_ladder(pool, family=family)
    except Exception:
        logger.debug('[couverture] cascade illisible pour %s', cls, exc_info=True)
        return {}
    if ladder.stage != 'internal' or ladder.direction != 'lower' or ladder.restriction != family:
        return {}
    # Valeur de la cascade = −taux manqué (plus haut = mieux) ; le rappel = 1 − taux manqué.
    return {m.model_key: round(1.0 + ladder.values[id(m)], 4) for m in pool if id(m) in ladder.values}


def couvrir_classes(classes, *, source: str = '', model_type: str = 'vision',
                    budget_vram_gb: float | None = None,
                    taches_admises=(),
                    preferer_segmentation: bool = False,
                    taille_preferee: str = '',
                    quality_intent=None,
                    strategie: str = 'couverture',
                    max_modeles: int = 4,
                    models_per_class: int = 1,
                    min_relative_recall: float | None = None, user=None) -> dict:
    """
    Ensemble MINIMAL de modèles couvrant `classes`, par recouvrement glouton.

    `user` (2026-10-18, `ROADMAP §29` étape 3) : le compte pour qui l'on couvre — seuls les
    modèles qu'il voit entrent au lot (`catalogue_visible_q`) ; sans compte, le système seul.

    `models_per_class` (2026-10-10) : au-delà de la couverture, AJOUTER des modèles jusqu'à ce
    que chaque classe couverte le soit par ce nombre de modèles (dans la limite `max_modeles`) —
    un ENSEMBLE, pour un appelant qui veut le rappel avant le coût (anonymiser : une plaque
    oubliée est une fuite). Les modèles d'une classe se départagent d'abord par leur rappel
    MESURÉ, lu par l'étage « mesure interne » de la cascade commune, la classe comme famille
    (`measured_recalls`, 2026-12-23) — ses règles de lot (`WAMA_QUALITE §4.1`) : les mesurés passent
    devant, les autres suivent comme avant. Quand ce lot a AUSSI
    une vitesse apprise sur cette carte (`eta_estimator.comparable_speeds`) et que le curseur est
    donné, le premier modèle de la classe est celui que le curseur désigne entre rappel et vitesse
    — l'arbitrage de toutes les apps (`model_selector.intent_choice`, 2026-10-11) : « Rapide » ne
    prend plus le plus gros. `min_relative_recall` est le PLANCHER que l'appelant déclare : la
    vitesse ne départage que les modèles qui trouvent au moins cette part de ce que trouve le
    meilleur de la classe (l'anonymizer : `RECALL_FLOOR`) — un modèle rapide qui ne trouve rien
    n'est pas un choix « rapide ».

    `quality_intent` (chantier C, 2026-09-20) : le curseur commun 0-100 — la brique en DÉRIVE
    elle-même ses préférences vision (`size_for_intent`, `segmentation_for_intent`) quand
    l'appelant ne les a pas posées explicitement. Une app vision n'a plus rien à décliner.

    À chaque tour on retient le modèle qui couvre le PLUS de classes encore non couvertes ; à
    égalité, le plus qualitatif (`quality_index`, cf. `model_manager/services/model_quality.py`).
    Glouton et non optimal : le recouvrement exact est NP-difficile, et sur des catalogues de
    quelques dizaines de modèles l'écart est négligeable devant le coût d'une recherche exacte.

    `preferer_segmentation` / `taille_preferee` sont des PRÉFÉRENCES de l'appelant, appliquées
    en départage — jamais en filtre : mieux vaut couvrir une classe avec un modèle non préféré
    que de ne pas la couvrir.

    `taches_admises` est le seul FILTRE de capacité, et il se DÉCLARE (vide = aucun filtre).
    Un classifieur annonce des classes sans savoir les localiser : `yolo11l-cls` déclare `plate`
    — l'assiette d'ImageNet — et le retenir pour flouter ne produirait aucune boîte. Ce n'est
    pas une préférence qu'on départage, c'est une incapacité. L'anonymizer déclare donc
    `('detect', 'segment')` ; une app qui veut juste étiqueter une image ne déclare rien.

    Retourne `{'modeles': [...], 'classes_non_couvertes': [...], 'couverture': 0..1}`.
    `couverture` vaut 1.0 quand tout est couvert ; les classes qu'aucun modèle installé ne sait
    détecter sont NOMMÉES plutôt que silencieusement ignorées — c'est ce qui permet à l'appelant
    de proposer une installation (cf. la prospection).
    """
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.eta_estimator import comparable_speeds
    from wama.model_manager.services.model_selector import intent_choice

    prefer_seg, preferred_size = bool(preferer_segmentation), (taille_preferee or '')
    if quality_intent is not None:
        prefer_seg = prefer_seg or segmentation_for_intent(quality_intent)
        preferred_size = preferred_size or size_for_intent(quality_intent)

    voulues = {normaliser_classe(c) for c in (classes or []) if c}
    if not voulues:
        return {'modeles': [], 'classes_non_couvertes': [], 'couverture': 0.0}

    qs = AIModel.objects.catalogue_visible_to(user).filter(is_downloaded=True, is_available=True)
    if model_type:
        qs = qs.filter(model_type=model_type)
    if source:
        from wama.common.sandbox import declaring_app   # une jumelle : modèles de sa source
        qs = qs.filter(source=declaring_app(source))
    if taches_admises:
        admises = set(taches_admises)
        qs = [m for m in qs if (m.capabilities or {}).get('task') in admises]
    candidats = [m for m in qs if _couvertes(m, voulues)]
    if budget_vram_gb is not None:
        # Filtre par modèle, pas sur la somme : les détections tournent séquentiellement dans
        # l'anonymizer. Un appelant qui les paralléliserait devrait borner le TOTAL lui-même.
        candidats = [m for m in candidats if (m.vram_gb or 0) <= budget_vram_gb]

    if strategie not in STRATEGIES:
        raise ValueError(f"strategie inconnue : {strategie!r} (attendu : {', '.join(STRATEGIES)})")

    # Les indices de qualité ne se comparent QUE si tout le lot en a un : l'échelle d'un
    # `quality_index` (−26,7 à 58,7) n'a rien à voir avec celle d'une VRAM (0,1 à 24 Go), et
    # les mélanger ferait gagner mécaniquement le premier modèle qualifié. Même règle que
    # `model_selector._rank_key`, pour que les deux couches classent pareil.
    tous_qualifies = bool(candidats) and all(m.quality_index is not None for m in candidats)

    def _departage(m):
        """Préférences de l'appelant, puis qualité. Jamais des filtres — seulement un ordre."""
        caps = m.capabilities or {}
        return (
            prefer_seg and caps.get('task') == 'segment',
            bool(preferred_size) and _taille_du_nom(m.name) == preferred_size,
            m.quality_index if tous_qualifies else (m.vram_gb or 0),
        )

    # Rappel MESURÉ par classe — l'étage « mesure interne » de la CASCADE COMMUNE, la classe comme
    # famille (`measured_recalls`, 2026-12-23, décision de Fabien) : ses règles de lot sont celles de
    # toute app (deux modèles au moins, mêmes références, le sous-ensemble mesuré classé, le modèle
    # non mesuré à sa suite). ⚠ Jusqu'au 2026-12-23, une classe n'était classée que si TOUS ses
    # candidats étaient mesurés — une règle propre à cette brique, plus stricte que la cascade.
    measured, picked = {}, {}
    for v in voulues:
        pool = [m for m in candidats if _couvertes(m, {v})]
        recalls = measured_recalls(pool, v)
        if recalls:
            measured[v] = recalls
            # La VITESSE n'entre que si le curseur est donné et que tout le sous-ensemble mesuré a
            # une vitesse apprise (même règle de lot) : le curseur désigne alors son modèle entre
            # rappel et vitesse ; les modèles d'ensemble suivants restent rangés par rappel.
            speeds = comparable_speeds(list(recalls)) if quality_intent is not None else {}
            if speeds:
                floor = (min_relative_recall or 0.0) * max(recalls.values())
                eligible = [k for k in recalls if recalls[k] >= floor]
                picked[v] = intent_choice(eligible, {k: recalls[k] for k in eligible},
                                          {k: speeds[k] for k in eligible}, quality_intent,
                                          key=lambda k: k)

    def _measured_recall(m, couvre) -> tuple:
        """(désigné par le curseur, mesuré, rappel) sur les classes couvertes que la mesure classe
        — le modèle que le curseur désigne passe devant, puis les mesurés par rappel, puis les
        autres (« le modèle non mesuré perd sa place »)."""
        values = [(picked.get(v) == m.model_key, True, measured[v][m.model_key])
                  for v in couvre if v in measured and m.model_key in measured[v]]
        return max(values) if values else (False, False, 0.0)

    def gain_for(targets):
        def gain(m):
            couvre = _couvertes(m, targets)
            if strategie == 'specialisation':
                # On maximise la SPÉCIALISATION, pas le recouvrement : le modèle qui déclare le
                # MOINS de classes au total (d'où le signe négatif) l'emporte, même s'il couvre
                # moins de classes demandées — c'est le prix assumé d'une meilleure détection.
                # `min(couvre, 1)` garde la garantie de progression : un modèle qui ne couvre
                # rien reste dernier et la boucle s'arrête proprement.
                # Le rappel MESURÉ passe AVANT ce proxy : il est la vérité que le proxy attendait.
                return (min(len(couvre), 1), _measured_recall(m, couvre),
                        -len(_classes_du_modele(m))) + _departage(m)
            return (len(couvre), _measured_recall(m, couvre)) + _departage(m)
        return gain

    retenus, restantes = [], set(voulues)

    def _retain(targets) -> set:
        """Retient le meilleur candidat pour `targets` ; rend les classes qu'il y prend
        (vide : plus aucun progrès possible)."""
        meilleur = max(candidats, key=gain_for(targets))
        taken = _couvertes(meilleur, targets)
        if taken:
            retenus.append({
                'model_key': meilleur.model_key,
                'name': meilleur.name,
                'path': meilleur.local_path or '',
                'classes': sorted(taken),
                'quality_index': meilleur.quality_index,
                'vram_gb': meilleur.vram_gb or 0,
            })
            candidats.remove(meilleur)
        return taken

    # 1. La COUVERTURE : chaque classe par au moins un modèle.
    while restantes and candidats and len(retenus) < max_modeles:
        couvertes = _retain(restantes)
        if not couvertes:
            break                      # plus aucun progrès possible : on s'arrête net
        restantes -= couvertes

    # 2. L'ENSEMBLE : des modèles de plus pour les classes couvertes trop peu de fois.
    while models_per_class > 1 and candidats and len(retenus) < max_modeles:
        short = {v for v in voulues - restantes
                      if sum(1 for r in retenus if v in r['classes']) < models_per_class}
        if not short or not _retain(short):
            break

    couverture = round((len(voulues) - len(restantes)) / len(voulues), 3)
    if restantes:
        logger.info("[couverture] %d/%d classes couvertes ; manquantes : %s",
                    len(voulues) - len(restantes), len(voulues), sorted(restantes))
    return {
        'modeles': retenus,
        'classes_non_couvertes': sorted(restantes),
        'couverture': couverture,
    }
