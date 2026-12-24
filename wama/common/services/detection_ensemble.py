"""Détection par un ENSEMBLE de modèles — l'union de leurs documents `detections` (2026-10-10).

POURQUOI. Anonymiser, c'est ne rien rater : une plaque oubliée suffit à casser l'anonymisation.
Le banc des plaques en caméra embarquée l'a mesuré — aucun détecteur seul ne dépasse 60 % de
rappel, mais leurs erreurs diffèrent (EgoBlur 59,5 %, RT-DETR 40 %, leur union 64,6 %). Jusqu'ici
l'union n'était possible qu'entre modèles ultralytics, dans `Anonymize` ; un détecteur d'une autre
famille (`transformers`, TorchScript) ne pouvait pas y entrer.

COMMENT. Les modèles ultralytics passent ENSEMBLE par `Anonymize` (une passe chacun, suivi et
pistes compris — rien ne change pour eux) ; chaque autre modèle passe par SON backend, résolu
par la porte commune (`backend_instance_for_key` : moteur déclaré au catalogue ↔ `ENGINE`), et
rend son propre document ; `detections.merge` les réunit. L'interpolation des trous, faite au
floutage, relie les détections par leur position : un détecteur sans suivi en profite aussi.

Consommateurs : l'anonymizer (process « Détection ») et le banc de rappel
(`model_manager/services/bench.py`), qui mesure chaque modèle par le MÊME chemin que celui qui
servira — un banc qui appellerait YOLO à sa façon mesurerait autre chose que ce qui floute.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Moteur des modèles que `Anonymize` charge lui-même (`YOLO(chemin)`).
ULTRALYTICS = 'ultralytics'


def engine_of(model_key: str) -> str:
    """Le moteur DÉCLARÉ au catalogue — la lecture commune (`backends.manager.engine_of`)."""
    from wama.common.backends.manager import engine_of as declared_engine
    return declared_engine(model_key)


def _scaled(progress, rank: int, count: int):
    """La progression d'UNE passe ramenée à sa part de l'ensemble (sinon la barre repartirait
    de zéro à chaque détecteur)."""
    if progress is None:
        return None
    return lambda done, total: progress(rank * max(total, 1) + done, count * max(total, 1))


class DetectorSet:
    """Les détecteurs d'un ensemble, CHARGÉS UNE FOIS puis appliqués média par média
    (2026-10-10) : un banc de 3 226 images ne recharge pas ses modèles 3 226 fois.

    `models` : descripteurs `{'model_key', 'path', 'name', 'classes', 'engine'?}` (forme de la
    couverture de classes) ; `engine` absent se lit au catalogue, et un modèle sans moteur
    déclaré est réputé ultralytics (les poids YOLO historiques)."""

    def __init__(self, models, *, user=None, source_dir=None, destination_dir=None):
        from wama.common.backends.anonymize import Anonymize
        from wama.common.backends.manager import backend_instance_for_key
        models = [dict(m) for m in models or []]
        for m in models:
            m.setdefault('engine', engine_of(m.get('model_key')) or ULTRALYTICS)
        yolo = [m for m in models if m['engine'] == ULTRALYTICS]
        self.engine = None
        if yolo:
            self.engine = Anonymize(source_dir=source_dir, destination_dir=destination_dir)
            with_path = [m for m in yolo if m.get('path')]
            # Aucun chemin désigné : le modèle par défaut d'`Anonymize`, comme avant l'ensemble.
            self.engine.load_model(**({'models': with_path} if with_path else {}))
        self.others = [(m, backend_instance_for_key(m['model_key'], user))
                       for m in models if m['engine'] != ULTRALYTICS]

    @property
    def passes(self) -> int:
        return (1 if self.engine else 0) + len(self.others)

    def detect(self, **kwargs) -> dict:
        """Le document `detections` de l'ensemble sur `kwargs['media_path']`. `kwargs` : ceux du
        process de détection (`classes2blur`, `detection_threshold`, `on_frame`, `progress`…),
        transmis à chaque détecteur — avec, pour un détecteur hors ultralytics, SES classes à
        la place de la demande."""
        from wama.common.utils import detections as dets
        progress = kwargs.pop('progress', None)
        docs, rank = [], 0
        if self.engine:
            docs.append(self.engine.detect(**kwargs, progress=_scaled(progress, rank, self.passes)))
            rank += 1
        for m, detector in self.others:
            wanted = m.get('classes') or kwargs.get('classes2blur')
            logger.debug("[ensemble] %s (%s) : %s", m['model_key'], m['engine'], wanted)
            # Un détecteur qui lit une description reçoit la part que le routeur lui CONFIE
            # (`prompt` du descripteur, `route_concepts`) ; sans elle, la description de la card.
            own = {'prompt': m['prompt']} if m.get('prompt') is not None else {}
            docs.append(detector.detect(**{**kwargs, 'classes2blur': wanted, **own},
                                        progress=_scaled(progress, rank, self.passes)))
            rank += 1
        # L'UNION des documents est LA fonction de fusion du type « détections » (2026-12-21) : la même
        # que l'étape commune « Meilleure version » tire pour les variations d'une card
        # (`fusion_process`), tirée ici du même registre — une seule union, deux usages.
        from wama.common.catalog.data_types import DataType
        from wama.common.services.fusion_process import fusion_method
        names = [str(rank) for rank in range(len(docs))]
        doc = fusion_method(DataType.DETECTIONS, UNION)(dict(zip(names, docs)), names)['document']
        logger.debug("[ensemble] %d détecteur(s), %d détection(s)", self.passes, dets.count(doc))
        return doc


#: La méthode de fusion d'un document de détections : l'UNION (`union_of_versions`).
UNION = 'union'


def union_of_versions(versions: dict, order) -> dict:
    """La sous-fonction de FUSION du type « détections » (`fusion_process.register_fusion`, inscrite par
    `common/apps.py`) : l'union des documents `versions` (`{nom: document}`), dans l'ordre `order` — un
    document par détecteur d'un ensemble (`DetectorSet`), ou par variation d'une card (l'étape « Meilleure
    version »). Anonymiser, c'est ne rien rater : rien n'est voté ni écarté, tout ce qu'un détecteur a vu
    reste (`detections.merge`).

    Le SUIVI COMMUN (2026-11-26, `ROADMAP §17quater` 2c) : un seul traceur sur l'union, après la
    détection — aucune boîte retirée, une piste à celles qu'il associe ; puis la confiance de chaque
    OBJET, par la règle commune « même objet » (`with_object_conf`).

    Rend l'analyse : `document` (l'union), `found` (son nombre de détections), `by_version` (celui de
    chaque document) et `summary` (ce que la ligne du process en dit)."""
    from wama.common.utils import detections as dets
    from wama.common.utils.detection_tracking import track_document
    names = [name for name in order if versions.get(name)]
    doc = dets.with_object_conf(track_document(dets.merge([versions[name] for name in names])))
    found = dets.count(doc)
    return {'document': doc, 'found': found,
            'by_version': {name: dets.count(versions[name]) for name in names},
            'summary': f"{found} détection(s) réunie(s)"}


#: Pourquoi une exception ne jouera PAS (`void` d'un pas) — ce que l'interface et la console en disent, dans les
#: deux sens du floutage (« Inverser » compris).
VOID_EXCEPTIONS = {
    'alone': "la consigne dit seulement ce qu'il faut épargner : nommez dans votre phrase ce qu'il faut flouter "
             "(« les visages sauf le plus proche »), ou n'y écrivez que ce qui doit rester net, sans « tout sauf », et "
             "activez « Inverser : tout sauf la sélection »",
    'lost': "la phrase dit « sauf », et rien n'en a été compris : dites ce qu'il faut flouter, puis « sauf » et ce qui "
            "s'en distingue (« les visages sauf le plus proche ») ; pour tout flouter autour d'un objet, n'écrivez que "
            "lui et activez « Inverser : tout sauf la sélection »",
    'somebody': "WAMA ne sait pas reconnaître précisément qui ou quoi : dans le doute, tout ce que vise cette "
                "exception sera flouté, corrigez ensuite dans la page d'édition",
    'same': "rien ne distingue cette exception du reste : dans le doute, tout ce qu'elle vise sera flouté, dites sa "
            "couleur, sa taille ou sa place, ou corrigez ensuite dans la page d'édition",
}


def route_concepts(concepts, *, cover, open_model_key: str = '') -> dict:
    """Le ROUTEUR de concepts (2026-11-24, `ROADMAP §17quater` A.2, décision de Fabien : « ce sont
    les mécanismes qui choisissent les modèles selon la description et le curseur ») : chaque
    concept d'une description va au détecteur DÉDIÉ qui le couvre — la couverture de l'appelant,
    rappel mesuré et curseur compris —, et ce qu'aucun ne couvre au modèle qui LIT une description
    (`open_model_key` : SAM3, LocateAnything), qui ne reçoit que cette part (`prompt`). Tous passent
    ensuite par le MÊME ensemble (`DetectorSet`) : un document, une sélection.

    `cover(concepts)` est la couverture de l'APP (ses arbitrages déclarés : tâches admises,
    spécialisation, ensemble par classe) ; elle rend `{'models': [descripteurs avec leurs
    'classes'], 'unsupported_classes': [...]}`, la forme de `model_coverage.couvrir_classes` telle
    que l'anonymizer la sert (`needs_parallel_detection`).

    Rend `{'models': [descripteurs], 'plan': [{'concept', 'by': [clés]}], 'unrouted': [...]}` —
    le plan dit, concept par concept, QUI le cherche (ce que l'interface montre de « ce que le
    système a compris ») ; `unrouted` : ce que personne ne cherchera (aucun modèle à description
    disponible), à DIRE.

    Un concept peut porter des ATTRIBUTS (2026-11-25, `ROADMAP §17quater` B : « red car »,
    `detection_attributes.read_concept`) : la couverture juge le concept NU (`car`, que YOLO
    connaît) ; un détecteur dédié cherche la classe, et le pas du plan garde ses attributs
    (`attrs`) — la qualification les mesure, la sélection les suit (`detections.within_request`).
    Le modèle qui lit une description reçoit la phrase ENTIÈRE et l'entend lui-même : son pas
    n'a pas d'`attrs`, il n'y a rien à mesurer après lui.

    Et une RELATION ou un RANG (même jour, `detection_attributes.read_request` : « nearest face of
    red person ») : l'objet auquel il appartient est cherché AUSSI, routé comme tout concept, et
    le pas le dit (`of` : `{'concept', 'attrs'?}`, `rank`) ; quand il n'est demandé que pour
    relier, il a son propre pas marqué `owner` — cherché, jamais flouté pour lui-même. Un contenant que le
    modèle à description cherche lui-même (« face of little girl wearing red ») est dit `described` dans `of` :
    sa réponse départage, aucune mesure ne le fera (`detections._belongs`, 2026-12-24).

    Et une EXCEPTION (2026-12-03, `read_exceptions` : « face except face in the foreground ») : ce qui
    est épargné a son pas marqué `except`, de la même forme, cherché comme tout concept et jamais
    flouté pour lui-même ; `from` dit le concept dont il sort (absent : il a été donné seul). Ses
    attributs se mesurent TOUJOURS, même sous un modèle à description. `void` dit pourquoi une exception
    ne jouera pas (`VOID_EXCEPTIONS`). La sélection n'en épargne que ce
    qui est PROUVÉ (`detections.within_request`)."""
    from wama.common.services.model_coverage import formes_equivalentes
    from wama.common.utils.detections import common_label
    from wama.common.utils.detection_attributes import (names_somebody, read_concept, read_exceptions, read_request)
    from wama.common.utils.natural_logic import is_everything
    requests, read, wanted, seen, exceptions, everything = [], {}, [], set(), [], False
    for phrase in concepts or ():
        if not phrase or phrase in seen:
            continue
        seen.add(phrase)
        asked, spared = read_exceptions(phrase)
        if spared and is_everything(asked):
            asked, everything = '', True
        if asked:
            requests.append(read_request(asked))
        exceptions += [dict(read_request(one), source=requests[-1]['phrase'] if asked else '') for one in spared]
    if everything:
        # « tout sauf les visages et les plaques » arrive en deux phrases, la seconde sans son « sauf » : rien
        # de nommé n'est à flouter, et l'appelant le refuse (un plan qui ne fait qu'épargner).
        exceptions = [dict(one, source='') for one in requests + exceptions]
        requests = []
    for spared in exceptions:
        # Ce qui ÉPARGNE se MESURE, jamais laissé à l'avis du modèle à description : « blue logo » est un
        # « logo » dont la couleur est prouvée, « face of red person » un visage dans une « person » rouge.
        for unit, attrs in (('phrase', 'attrs'), ('of', 'of_attrs')):
            if spared.get(unit):
                spared[unit], spared[attrs] = read_concept(spared[unit])
    # Donnée seule (« face, car, except Paul »), une exception vaut pour chaque demande voisine.
    beside = [request['phrase'] for request in requests] or ['']
    precise = [any(names_somebody(dict(one, source=source)) for source in ([one['source']] if one['source'] else beside))
               for one in exceptions]
    searched = requests + [one for one, somebody in zip(exceptions, precise) if not somebody]
    for request in searched:
        for unit in (request['phrase'], request.get('of')):
            if unit and unit not in read:
                read[unit] = read_concept(unit)
                if read[unit][0] not in wanted:
                    wanted.append(read[unit][0])
    phrases = list(read)
    # Rien à chercher (« tout sauf moi ») : le plan dit quand même ce qui a été compris.
    covered = (cover(wanted) or {}) if wanted else {}
    models = [dict(m) for m in covered.get('models') or []]
    # Couvert = un modèle RETENU le déclare (alias compris) — lu sur les modèles eux-mêmes, pas sur
    # une liste rendue à côté : un concept que rien ne déclare n'est jamais tenu pour cherché.
    claimed = set()
    for m in models:
        for name in m.get('classes') or []:
            claimed |= formes_equivalentes(name)
    left = [c for c in wanted if not (formes_equivalentes(c) & claimed)]
    # Le modèle à description reçoit les PHRASES de ce qu'il cherche, attributs compris.
    open_part = [p for p in phrases if read[p][0] in left]
    if open_part and open_model_key:
        models.append({'model_key': open_model_key, 'path': None, 'name': open_model_key,
                       'classes': None, 'prompt': ', '.join(open_part)})
    def step_of(unit):
        concept, attrs = read[unit]
        if concept in left:
            return {'concept': unit, 'by': [open_model_key] if open_model_key else []}
        forms = formes_equivalentes(concept)
        by = [m.get('model_key') or m.get('name') for m in models
              if any(formes_equivalentes(c) & forms for c in m.get('classes') or [])]
        return {'concept': concept, 'by': by, **({'attrs': attrs} if attrs else {})}

    def request_step(request):
        step = step_of(request['phrase'])
        if request.get('attrs'):
            step['attrs'] = {**(step.get('attrs') or {}), **request['attrs']}
        if request.get('rank'):
            step['rank'] = request['rank']
            # …son numéro et le nombre gardé (2026-12-05 : « la 2ᵉ plus à droite », « les deux plus proches »).
            step.update({key: request[key] for key in ('nth', 'count') if request.get(key)})
        if request.get('of'):
            owner = step_of(request['of'])
            step['of'] = {key: owner[key] for key in ('concept', 'attrs') if key in owner}
            if request.get('of_attrs'):
                step['of']['attrs'] = request['of_attrs']
            # Le contenant que le modèle à description cherche LUI-MÊME, sans rien à mesurer après lui : ce
            # qu'il rend est sa réponse, et la sélection s'y fie (`detections._belongs`, 2026-12-24).
            if open_model_key and read[request['of']][0] in left and not step['of'].get('attrs'):
                step['of']['described'] = True
        return step

    plan, targets = [], {request['phrase'] for request in requests}
    plan += [request_step(request) for request in requests]
    for spared, somebody in zip(exceptions, precise):
        step = ({'concept': ' of '.join(filter(None, (spared['phrase'], spared.get('of')))), 'by': []} if somebody
                else request_step(spared))
        step['except'] = True
        # Ce qui épargne se MESURE (ci-dessus) : le contenant d'une exception n'est jamais cru sur sa réponse.
        (step.get('of') or {}).pop('described', None)
        if spared['source']:
            step['from'] = step_of(spared['source'])['concept']
        if not requests:
            step['void'] = 'alone'
        elif somebody:
            step['void'] = 'somebody'
        elif common_label(step['concept']) == common_label(step.get('from')) and not any(step.get(key) for key in ('attrs', 'rank', 'of')):
            step['void'] = 'same'
        plan.append(step)
    owners = []
    for request in searched:
        unit = request.get('of')
        if unit and unit not in targets and unit not in owners:
            owners.append(unit)
            plan.append({'concept': step_of(unit)['concept'], 'by': step_of(unit)['by'],
                         'owner': True})
    return {'models': models, 'plan': plan,
            'unrouted': [] if open_model_key else open_part}


def detect_with_models(models, *, user=None, source_dir=None, destination_dir=None,
                       **kwargs) -> dict:
    """Le document `detections` de l'ENSEMBLE `models` sur UN média — `DetectorSet` à usage
    unique (le process « Détection » d'une card)."""
    return DetectorSet(models, user=user, source_dir=source_dir,
                       destination_dir=destination_dir).detect(**kwargs)
