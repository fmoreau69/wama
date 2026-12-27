"""
Étage 3 de l'échelle des signaux — la MESURE INTERNE d'un modèle (`WAMA_QUALITE.md §4.1`, ⑧).

Les trois étages vivent côte à côte, un module chacun : `model_quality` (a priori structurel),
`benchmark_sync` (bancs TIERS), et celui-ci (ce que WAMA a MESURÉ elle-même, sur les données du
labo, contre une référence humaine — `common.models.ResultEvaluation`).

⭐ DANS LE TRI depuis le 2026-10-14 (Q3 tranchée par Fabien : « étage 3 générique ») — la
sélection la LIT ici (`model_selector._internal_values`), toujours sans rien écrire au catalogue :
la projection que le paragraphe suivant annonçait est une lecture, pas une écriture.

RABATTUE À LA LECTURE, JAMAIS ÉCRITE AU CATALOGUE (2026-09-23) — même motif que la résidence
des modèles dans `api_models_db`. Deux raisons, toutes deux mesurées au code :
  • « en lecture d'abord » (décision Q3) : la sélection lit `benchmark_index` et
    `benchmark_meta['family_scores']` (`model_selector._quality_scalars`) ; une note qui n'y est
    pas écrite ne peut PAS entrer dans un tri, par construction ;
  • `sync_benchmarks` REMPLACE `benchmark_meta` entier pour chaque modèle apparié
    (`benchmark_sync.synchronize`) : une clé `internal` y serait effacée à chaque passe (Q8).
Le jour où la note entrera dans la sélection, c'est une PROJECTION de ce calcul qu'on écrira —
et cette fonction restera sa seule définition.

LES RÈGLES D'UNE ÉCHELLE (celles de `benchmark_sync`, reprises telles quelles) :
  • une échelle NOMMÉE : `internal_<métrique>_<protocole>` — jamais une valeur nue ;
  • son SENS voyage avec elle (`direction`) : un WER se trie à l'envers d'un score ;
  • le taux est celui du CORPUS mesuré (Σ erreurs / Σ longueurs de référence), pas une moyenne
    de taux — 3 mots ne pèsent pas autant que 3 000 ;
  • une POPULATION : deux modèles ne se comparent que mesurés sur les MÊMES références ; le rang
    ne se lit qu'à l'intérieur de ce groupe, et seulement s'il compte plusieurs modèles — au tirage,
    deux lignes de banc qui déclarent le même espace d'items (jeu et juge, `ITEM_SPACE_KEY`) se
    comparent sur leurs items COMMUNS (2026-12-24, `internal_scores(common=True)`) ;
  • l'ACCUMULATION se dit (éléments, références, mots) : une note sur trois phrases est une
    anecdote, et c'est au lecteur de le voir, pas à un seuil inventé ici de le cacher.
Les résultats EXTERNES (`external:…`, port `work_result`) sont mesurables mais n'ont pas de note :
ce ne sont pas des modèles du parc.
"""
from __future__ import annotations

import logging
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

SCALE_PREFIX = 'internal'


def scale_name(metric: str, protocol: str) -> str:
    return f'{SCALE_PREFIX}_{metric}_{protocol}'


#: La clé du détail d'une ligne qui range ses items par FAMILLE — `{famille: [noms d'items]}`, des
#: clés de `PER_ITEM_KEY` (le banc OCR : les pages manuscrites, les tableaux…, `bench.page_families`).
FAMILIES_KEY = 'families'

#: Le GROUPE d'items dans une famille (2026-12-25, décision de Fabien : « la comparaison devrait se
#: faire par couple de langues ») : un item nommé `<groupe>/<id>` en fait partie — les phrases d'une
#: paire de langues de la note de traduction (`en-pl/17`, `bench.read_translation_reference`, nom du
#: groupe : `measures.translation_group`). La part d'une famille restreinte à un groupe se nomme
#: `<famille>/<groupe>` (`group_family`) : elle se DÉRIVE des noms d'items, rien de plus n'est rangé.
GROUP_SEP = '/'

#: La clé du détail d'une note qui GARDE les échecs de sa mesure, par groupe d'items (la paire d'une
#: traduction, la catégorie d'une page d'OCR) — `{groupe: {items, attempts, recovered, measured}}` : les
#: items tombés au moins une fois, leurs tentatives en échec, ceux qu'une relance a rattrapés
#: (`network_retry.retry_rounds`), et les items MESURÉS — CUMULÉS d'une mesure à l'autre
#: (`fold_failed_attempts`). La connaissance des échecs d'un modèle, qu'une reprise réussie ni une
#: nouvelle mesure n'effacent (décision 2 de Fabien, 2026-12-25) ; lue par `evaluation_failures`. Les
#: notes rangées le 25/12 avant le cumul disent `sentences` pour `items`, sans `measured`.
#: Depuis le 2026-12-26 (Fabien : une panne du fournisseur « surement pas un échec de traduction »,
#: « classé à part, plutôt dans une note de disponibilité pour les distants »), chaque groupe sépare
#: aussi ce qui revient au MODÈLE de ce qui revient à sa SOURCE (`FAILURE_SPLIT_KEYS`, lus par
#: `failure_split`) : `model` les items dont l'échec restant est une réponse du modèle (refus, réponse
#: vide), `provider` les tentatives tombées sur une panne passagère, `provider_lasting` les items que la
#: panne a empêchés jusqu'au bout — ceux-là n'ont pas de résultat, ils ne se rangent pas.
FAILED_ATTEMPTS_KEY = 'failed_attempts_by_pair'
FAILURE_SPLIT_KEYS = ('model', 'provider', 'provider_lasting')


#: La clé du détail d'une note de banc qui garde ses mesures REMPLACÉES, la plus ancienne d'abord —
#: `[{'at', 'replaced_at', 'value', 'protocol', 'reference', 'conditions', …}]` (`write_bench_note`).
EARLIER_KEY = 'earlier_measures'
#: Les conditions de la mesure rangée (`pass_conditions.conditions_of` : machine, librairies,
#: quantification) — les mêmes que celles d'un passage de card (`ItemRevision.conditions`).
CONDITIONS_KEY = 'conditions'
#: Une note COMPLÉTÉE groupe par groupe (la traduction, paire par paire) : la date et les conditions de
#: CHAQUE groupe — `{groupe: {'at', 'conditions'}}`. La date de la note est celle du dernier passage,
#: elle ne dit rien d'une paire mesurée avant.
GROUP_MARKS_KEY = 'group_marks'
#: Dans une mesure remplacée, les seuls groupes que le passage a REFAITS — `{groupe: mesure d'avant}`.
#: Une clé à elle : le détail d'un banc a parfois un `groups` d'une autre nature (les catégories de
#: pages d'OCR), recopié à côté.
REPLACED_GROUPS_KEY = 'replaced_groups'
#: Ce qu'une mesure remplacée garde de son détail : ses comptes, jamais ses listes par item (1,2 Mo pour
#: une note de traduction de 28 paires), que la note courante porte seule. Une clé plus longue est
#: écartée, et la mesure le dit (`left_out`).
MAX_EARLIER_CHARS = 2000


def write_bench_note(where: dict, values: dict, groups: dict = None, completes: bool = True,
                     played: bool = True) -> None:
    """Range la note d'un banc (`where` : la ligne ; `values` : ses champs, `detail` compris) en GARDANT la
    mesure qu'elle remplace (Fabien, 2026-12-26 : « un rejeu ultérieur du lot pourrait agréger les données
    d'évaluation sous forme de versions dans les données directement » ; avis du concile du même jour :
    ajouter une mesure à chaque rejeu). Un lot de cards a déjà cet historique (`ItemRevision.measures`) ;
    un banc n'a pas de card, sa note le porte.
    `groups` : pour une note COMPLÉTÉE groupe par groupe (la traduction, paire par paire), les groupes que
    ce passage a mesurés, `{groupe: mesure d'avant, ou None s'il est neuf}` — seuls les groupes refaits
    sont remplacés, et chacun garde SA date et SES conditions. Sans `groups`, sous un autre protocole, ou
    quand le passage n'a rien REPRIS de la note (`completes` faux), la note entière est remplacée.
    `played` : False quand le passage n'a RIEN rejoué (les tentatives gardées du banc du code) — la même
    mesure (valeur et items) rangée de nouveau n'en remplace aucune et garde sa date."""
    import json

    from django.db import transaction
    from django.utils import timezone
    from wama.common.models import ResultEvaluation
    from wama.common.services.pass_conditions import conditions_of
    detail = dict(values.get('detail') or {})
    now = timezone.now().isoformat(timespec='seconds')
    try:
        conditions = conditions_of([values.get('model_key')])
    except Exception as exc:  # noqa: BLE001 — une mesure se range même sans ses conditions
        logger.debug('[bench] conditions de la mesure non lues (%s: %s)', type(exc).__name__, exc)
        conditions = None
    with transaction.atomic():
        old = ResultEvaluation.objects.select_for_update().filter(**where).first()
        old_detail = (old.detail or {}) if old else {}
        earlier = list(old_detail.get(EARLIER_KEY) or [])
        same_protocol = old is not None and old.protocol == values.get('protocol')
        completed = groups is not None and completes and same_protocol
        repeated = (not played and same_protocol and old.reference_sha256 == values.get('reference_sha256')
                    and old.value == values.get('value')
                    and old_detail.get(PER_ITEM_KEY) == detail.get(PER_ITEM_KEY))
        marks = dict(old_detail.get(GROUP_MARKS_KEY) or {}) if completed else {}
        if old is not None and not repeated:
            kept = {'at': old.measured_at.isoformat(timespec='seconds'), 'replaced_at': now,
                    'value': old.value, 'protocol': old.protocol, 'reference': old.reference_sha256,
                    'reference_name': old.reference_name}
            if completed:
                again = {group: {**before, **(marks.get(group) or {})}
                         for group, before in groups.items() if before is not None}
                kept = {**kept, 'value': None, REPLACED_GROUPS_KEY: again} if again else None
            else:
                # Les échecs gardés suivent la note (`fold_failed_attempts`) — sauf vers un autre protocole.
                carried = {EARLIER_KEY, PER_ITEM_KEY, FAMILIES_KEY} | (
                    {FAILED_ATTEMPTS_KEY} if same_protocol else set())
                left_out = []
                for name, value in old_detail.items():
                    if name in carried or name in kept:
                        continue
                    # Ces deux-là grandissent avec les paires (28 en dépassent le plafond) et ne sont nulle
                    # part ailleurs : toujours gardées.
                    if (name not in (FAILED_ATTEMPTS_KEY, GROUP_MARKS_KEY)
                            and len(json.dumps(value)) > MAX_EARLIER_CHARS):
                        left_out.append(name)
                    else:
                        kept[name] = value
                if left_out:
                    kept['left_out'] = sorted(left_out)
            if kept:
                earlier.append(kept)
        if earlier:
            detail[EARLIER_KEY] = earlier
        if groups is not None:
            mark = {'at': now, **({CONDITIONS_KEY: conditions} if conditions else {})}
            detail[GROUP_MARKS_KEY] = dict(sorted({**marks, **{group: mark for group in groups}}.items()))
        elif repeated:
            if old_detail.get(CONDITIONS_KEY):
                detail[CONDITIONS_KEY] = old_detail[CONDITIONS_KEY]
        elif conditions:
            detail[CONDITIONS_KEY] = conditions
        if repeated:
            # `update` laisse `measured_at` (auto_now) : la mesure date de quand elle a été JOUÉE.
            ResultEvaluation.objects.filter(pk=old.pk).update(**{**values, 'detail': detail})
        else:
            ResultEvaluation.objects.update_or_create(**where, defaults={**values, 'detail': detail})


def earlier_measures(model_keys=None) -> Dict[str, List[dict]]:
    """`{model_key: [{'metric', 'direction', 'at', 'value', 'replaced_groups', …}]}` — les mesures
    REMPLACÉES des notes de banc, la dernière remplacée d'abord. Lit la seule clé, pas le détail entier."""
    from wama.common.models import ResultEvaluation
    rows = ResultEvaluation.objects.filter(detail__has_key=EARLIER_KEY)
    if model_keys is not None:
        rows = rows.filter(model_key__in=list(model_keys))
    found: Dict[str, List[dict]] = {}
    for model_key, metric, direction, earlier in rows.values_list(
            'model_key', 'metric', 'direction', f'detail__{EARLIER_KEY}'):
        found.setdefault(model_key, []).extend(
            {**one, 'metric': metric, 'direction': direction} for one in reversed(earlier or []))
    return {key: sorted(rows, key=lambda one: str(one.get('replaced_at')), reverse=True)
            for key, rows in found.items()}


def failure_split(counts: dict) -> dict:
    """La part du MODÈLE et celle de sa SOURCE dans les échecs gardés d'un groupe (`FAILED_ATTEMPTS_KEY`)
    — `{'model', 'provider', 'provider_lasting'}`. Un groupe gardé avant le 2026-12-26 ne les sépare
    pas : ses items rattrapés par une relance sont des pannes passagères (seules elles se reprennent,
    `network_retry.retry_rounds`) ; ceux qui restent en échec, on ne sait pas — comptés au modèle,
    comme avant, chacun pour une tentative."""
    if 'model' in counts:
        return {key: int(counts.get(key) or 0) for key in FAILURE_SPLIT_KEYS}
    items = int(counts.get('items') or counts.get('sentences') or 0)
    model = max(0, items - int(counts.get('recovered') or 0))
    return {'model': model, 'provider': max(0, int(counts.get('attempts') or 0) - model),
            'provider_lasting': 0}


def fold_failed_attempts(kept: dict, attempts: dict, failures, measured: dict,
                         kept_items: dict = None, provider: dict = None, unavailable=()) -> dict:
    """Le `FAILED_ATTEMPTS_KEY` d'une note après une mesure : celui que la note portait (`kept`, la
    valeur rangée), PLUS la mesure du jour — `attempts` `{item: tentatives en échec}`
    (`retry_rounds`), `failures` les items encore en échec, `measured` `{groupe: items mesurés}`.
    Cumulé, jamais remplacé : la connaissance des échecs se CONSERVE (Fabien, 2026-12-25), et chaque
    groupe compte ses items mesurés, dénominateur du taux (`evaluation_failures`) — même sans échec.
    `kept_items` : les items que la note portait AVANT cette mesure (`PER_ITEM_KEY`) — le dénominateur
    d'un groupe rangé avant le cumul (sans `measured`), pour que ses échecs passés gardent les
    phrases mesurées avec eux. Une même règle pour toute évaluation (traduction, OCR).
    `provider` `{item: tentatives tombées sur une panne passagère}` et `unavailable` (les items dont
    l'échec RESTANT est une panne) — `retry_rounds` — séparent la part de la source de celle du modèle
    (`failure_split`) ; un groupe gardé avant cette séparation est d'abord lu par elle."""
    provider = provider or {}
    unavailable = set(unavailable or ())
    folded = {group: dict(counts) for group, counts in (kept or {}).items()}
    for group, counts in folded.items():
        if 'measured' not in counts:
            counts['measured'] = sum(1 for item in kept_items or ()
                                     if (item.split(GROUP_SEP, 1)[0] if GROUP_SEP in item else '') == group)
    for group, n in (measured or {}).items():
        seen = folded.setdefault(group, {})
        seen['measured'] = int(seen.get('measured') or 0) + int(n)
    for item, count in (attempts or {}).items():
        group = item.split(GROUP_SEP, 1)[0] if GROUP_SEP in item else ''
        seen = folded.setdefault(group, {})
        if 'model' not in seen:
            seen.update(failure_split(seen))
        seen['items'] = int(seen.get('items') or seen.pop('sentences', 0) or 0) + 1
        seen['attempts'] = int(seen.get('attempts') or 0) + int(count)
        seen['recovered'] = int(seen.get('recovered') or 0) + (item not in failures)
        seen['provider'] += int(provider.get(item) or 0)
        if item in unavailable:
            seen['provider_lasting'] += 1
        elif item in failures:
            seen['model'] += 1
    return dict(sorted(folded.items()))


def evaluation_failures(model_keys=None) -> Dict[str, dict]:
    """`{model_key: {'items', 'failed_items', 'attempts', 'recovered'}}` — ce que les notes de banc
    gardent des échecs de chaque modèle (`FAILED_ATTEMPTS_KEY`), toutes évaluations confondues :
    `items` mesurés, `failed_items` tombés au moins une fois, `attempts` en échec, `recovered` par une
    relance. Le dénominateur ne compte que les groupes dont la note garde les échecs (`measured`, ou,
    pour une note d'avant le cumul, ses items de ce groupe) : une paire mesurée avant que les échecs
    ne se gardent ne sous-estime pas le taux. Un modèle dont aucune note ne garde d'échec est absent.
    Et la part de chacun (2026-12-26, `failure_split`) : `model` les items en échec du MODÈLE,
    `provider` les tentatives tombées sur une panne de sa SOURCE, `provider_lasting` les items que la
    panne a empêchés jusqu'au bout, `calls` les appels faits (un par item mesuré, plus chaque relance)
    — le dénominateur de la disponibilité. Un modèle qu'une panne empêche d'avoir sa PREMIÈRE note
    compte aussi : ses échecs l'attendent (`pending_passes.waiting_failures`)."""
    from wama.common.models import ResultEvaluation

    from .pending_passes import waiting_failures
    rows = ResultEvaluation.objects.filter(**{f'detail__has_key': FAILED_ATTEMPTS_KEY})
    if model_keys is not None:
        rows = rows.filter(model_key__in=list(model_keys))
    found: Dict[str, dict] = {}
    waiting = [(key, {FAILED_ATTEMPTS_KEY: groups}) for key, groups in waiting_failures(model_keys)]
    # La seule clé des échecs ; les items (jusqu'à 1,2 Mo) ne se lisent que pour une note d'avant le cumul.
    noted = []
    for pk, model_key, groups in rows.values_list('pk', 'model_key', f'detail__{FAILED_ATTEMPTS_KEY}'):
        detail = {FAILED_ATTEMPTS_KEY: groups}
        if any(counts.get('measured') is None for counts in (groups or {}).values()):
            detail[PER_ITEM_KEY] = rows.filter(pk=pk).values_list(f'detail__{PER_ITEM_KEY}', flat=True).first()
        noted.append((model_key, detail))
    for model_key, detail in [*noted, *waiting]:
        seen = found.setdefault(model_key, {'items': 0, 'failed_items': 0, 'attempts': 0, 'recovered': 0,
                                            'model': 0, 'provider': 0, 'provider_lasting': 0, 'calls': 0})
        per_item = (detail or {}).get(PER_ITEM_KEY)
        per_item = per_item if isinstance(per_item, dict) else {}
        for group, counts in ((detail or {}).get(FAILED_ATTEMPTS_KEY) or {}).items():
            measured = counts.get('measured')
            if measured is None:
                measured = sum(1 for item in per_item
                               if (item.split(GROUP_SEP, 1)[0] if GROUP_SEP in item else '') == group)
            failed = int(counts.get('items') or counts.get('sentences') or 0)
            tried = int(counts.get('attempts') or 0)
            recovered = int(counts.get('recovered') or 0)
            seen['items'] += int(measured or 0)
            seen['failed_items'] += failed
            seen['attempts'] += tried
            seen['recovered'] += recovered
            for key, n in failure_split(counts).items():
                seen[key] += n
            # Un appel par item, plus une relance par tentative en échec — sauf la dernière d'un item
            # resté en échec, qui n'a pas été relancée.
            seen['calls'] += int(measured or 0) + tried - (failed - recovered)
    return found


def group_family(family: str, group: str) -> str:
    """La part de `family` restreinte au groupe `group` (`GROUP_SEP`), '' sans l'une ou l'autre."""
    return f'{family}{GROUP_SEP}{group}' if family and group else ''


def _family_items(detail: dict, family: str):
    """Les items de `family` dans le détail d'une ligne, avec leurs comptes — `{item: [erreurs,
    longueur]}`, None quand la ligne ne range pas cette famille (ou ne porte pas ses items). Une
    famille que la ligne ne range pas sous ce nom et qui en nomme un GROUPE (`group_family`) : ses
    items nommés `<groupe>/…` — un groupe MOTIF (`fnmatch`, le repli `*-pl` de
    `measures.group_fallbacks`, 2026-12-25) : les items de tous les groupes qu'il désigne."""
    import fnmatch
    families = (detail.get(FAMILIES_KEY) or {}) if family else {}
    names = families.get(family)
    group = None
    if not names and family and GROUP_SEP in family:
        base, _sep, group = family.rpartition(GROUP_SEP)
        names = families.get(base)
    per_item = detail.get(PER_ITEM_KEY)
    if not names or not isinstance(per_item, dict):
        return None
    return {str(name): per_item[name] for name in names
            if name in per_item and (group is None or fnmatch.fnmatchcase(
                str(name).partition(GROUP_SEP)[0] if GROUP_SEP in str(name) else '', group))}


def sole_family(detail: dict) -> str:
    """La famille qui range TOUS les items d'une ligne, quand elle est la seule — '' sinon.

    Décision B1 de Fabien (2026-12-21, `WAMA_QUALITE §10.13` M7) : une ligne mono-famille ne compte
    que pour SA famille, jamais pour la ligne entière — un modèle mesuré sur le seul code (`coding`,
    banc `code-fix`) ne se classe pas pour tout tirage de modèle de langue (assistant, résumé,
    traduction), et ne s'y juge pas dominé."""
    per_item = detail.get(PER_ITEM_KEY)
    families = [(f, names) for f, names in (detail.get(FAMILIES_KEY) or {}).items() if names]
    if len(families) != 1 or not isinstance(per_item, dict) or not per_item:
        return ''
    family, names = families[0]
    return str(family) if set(per_item) <= {str(n) for n in names} else ''


#: La part d'une échelle restreinte à l'USAGE d'une card (2026-12-19, `WAMA_QUALITE §10.13` M5
#: marche 2) se marque comme une famille, préfixée : `usage:<usage>` (`USAGE_PROFILES`). Une famille
#: range des items DANS une ligne ; un usage retient des lignes ENTIÈRES, celles dont la référence
#: vient d'un jeu qui le sert (`measures.usage_datasets`). Même chemin ensuite : la sélection, les
#: paires indiscernables.
USAGE_TAG = 'usage:'


def usage_tag(usage: str) -> str:
    return f'{USAGE_TAG}{usage}' if usage else ''


class _UsageRows:
    """Les lignes qui servent un usage : `serves(reference_name)` — le jeu de la référence
    (`measures.dataset_of_reference`) parmi ceux qui servent l'usage, lu une fois par nom."""

    def __init__(self, usage: str):
        from wama.common.catalog.measures import dataset_of_reference, usage_datasets
        from wama.common.services.datasets import manifests
        self._corpus = manifests() if usage else {}
        self._datasets = usage_datasets(usage, self._corpus) if usage else set()
        self._of = dataset_of_reference
        self._known: Dict[str, bool] = {}

    def __bool__(self):
        return bool(self._datasets)

    def serves(self, reference_name: str) -> bool:
        name = str(reference_name or '')
        if name not in self._known:
            self._known[name] = self._of(name, self._corpus) in self._datasets
        return self._known[name]


def distinct_models(keys) -> Dict[str, str]:
    """`{clé: clé qui représente son modèle}` — un modèle noté chez deux fournisseurs (une mesure refaite par
    choix explicite) porte deux clés et n'est qu'UN modèle (`cloud_models.served_elsewhere`). LE décompte de
    « combien de modèles sont notés », pour le tirage et pour ce qui annonce qu'il pourra classer."""
    from .cloud_models import served_elsewhere
    keys = set(keys)
    twins = served_elsewhere(keys, keys) if len(keys) > 1 else {}
    return {key: min({key} | twins.get(key, set())) for key in keys}


def measured_families(min_models: int = 2) -> set:
    """Les familles qu'au moins `min_models` modèles portent dans leur mesure (`FAMILIES_KEY`) —
    celles sur lesquelles le tirage peut CLASSER (`model_selector._internal_values` : une famille
    portée par un seul modèle retombe sur la mesure entière). Un appelant qui chercherait le type
    de ses pages pour rien s'en abstient (relecture du 2026-12-06 : la détection coûte des secondes
    par page)."""
    carriers: Dict[str, set] = {}
    for model_key, families in _measured_families_by_row():
        for family, names in families.items():
            if names:
                carriers.setdefault(family, set()).add(model_key)
    models = distinct_models(set().union(*carriers.values()))
    return {family for family, keys in carriers.items()
            if len({models[key] for key in keys}) >= min_models}


def _measured_families_by_row(family: str = ''):
    """`(model_key, {famille: [items]})` de chaque ligne de mesure WAMA qui range des familles — les
    notes publiées par des tiers (`EXTERNAL_PREFIX`) n'en sont pas. La lecture unique des deux
    décomptes ci-dessous (relecture du 2026-12-25 : `measured_groups` recopiait la requête).
    `family` : les seules lignes qui rangent cette famille — sans elle, toutes."""
    from wama.common.models import ResultEvaluation
    from wama.common.services.result_evaluation import EXTERNAL_PREFIX

    rows = (ResultEvaluation.objects.exclude(model_key='')
            .exclude(model_key__startswith=EXTERNAL_PREFIX)
            .filter(detail__has_key=FAMILIES_KEY).only('model_key', 'detail'))
    if family:
        # La seule famille demandée : la fiche des langues ne lit plus les notes d'OCR ni de code.
        rows = rows.filter(**{f'detail__{FAMILIES_KEY}__has_key': family})
    for r in rows:
        yield r.model_key, (r.detail or {}).get(FAMILIES_KEY) or {}


def group_carriers(family: str) -> Dict[str, set]:
    """`{groupe: {model_key, …}}` — les GROUPES d'items de `family` (`GROUP_SEP` : les paires de
    langues de la note de traduction) et les modèles mesurés qui les portent, une clé par modèle
    (`distinct_models`). Lu par le tirage
    (`measured_groups`) et par la fiche des langues (`catalog.languages.measured_pairs`) : un seul
    décompte de « quelles paires sont mesurées, par qui » (relecture du 2026-12-25 — la fiche lisait
    les clés `scores` des notes, à part)."""
    carriers: Dict[str, set] = {}
    for model_key, families in _measured_families_by_row(family):
        for name in families.get(family) or ():
            group, sep, _rest = str(name).partition(GROUP_SEP)
            if sep and group:
                carriers.setdefault(group, set()).add(model_key)
    models = distinct_models(set().union(*carriers.values()))
    return {group: {models[key] for key in keys} for group, keys in carriers.items()}


def measured_groups(family: str, min_models: int = 2) -> list:
    """Les groupes de `family` (`group_carriers`) qu'au moins `min_models` modèles portent — ceux sur
    lesquels un tirage peut classer (`model_selector._internal_values`), dans l'ordre alphabétique.
    La photo des tirages en tire un tirage par groupe (`draw_snapshot._service_draws`, 2026-12-25)."""
    return sorted(g for g, keys in group_carriers(family).items() if len(keys) >= min_models)


#: L'ESPACE d'items d'une ligne comparable sur ses items COMMUNS (2026-12-24, décision de Fabien :
#: « comparaison sur les phrases communes ») se marque en tête de la clé d'item : `space:<espace>`.
SPACE_TAG = 'space:'

#: L'espace d'items que la ligne de banc DÉCLARE (`detail[ITEM_SPACE_KEY]`), écrit par le banc qui la
#: range (`bench.translation_item_space`) : le JEU d'où viennent ses références et le JUGE de ses items
#: (format, librairie et sa signature). Deux lignes du même espace nomment et jugent leurs items de la
#: même façon — les phrases `<paire>/<id>` de FLORES+, dans le jeu fr↔en comme dans le pivot anglais —,
#: elles se comparent sur leurs items communs (`common_items`). Une ligne qui n'en déclare pas garde la
#: règle des populations identiques (revérification à neuf du 2026-12-25 : l'espace était DÉDUIT du jeu
#: pour toute référence, juge ignoré — une autre version de sacrebleu, ou les pages imprimées et
#: manuscrites d'un jeu d'OCR, s'y seraient comparées).
ITEM_SPACE_KEY = 'item_space'


def _mixed_populations(rows) -> set:
    """Les échelles `(métrique, protocole, sens)` dont les lignes de banc (`PER_ITEM_KEY`) portent
    PLUSIEURS populations (empreintes) : seules celles-là se comparent sur leurs items communs — une
    échelle d'une seule population se calcule comme avant."""
    shas: Dict[tuple, set] = {}
    for r in rows:
        per_item = (r.detail or {}).get(PER_ITEM_KEY)
        if isinstance(per_item, dict) and per_item:
            shas.setdefault((r.metric, r.protocol, r.direction), set()).add(r.reference_sha256)
    return {scale for scale, found in shas.items() if len(found) > 1}


def _declared_space(detail: dict) -> str:
    """L'espace d'items que la ligne déclare (`ITEM_SPACE_KEY`), '' sans déclaration."""
    return str((detail or {}).get(ITEM_SPACE_KEY) or '')


def common_items(members: Dict[str, dict], anchors=()) -> tuple:
    """`(modèles retenus, noms d'items communs)` d'un ensemble de modèles mesurés dans un même espace
    d'items — `members` : `{clé: {nom d'item: [erreurs, longueur]}}`. Les items que TOUS les retenus
    ont mesurés, au moins `MIN_PAIRED_ITEMS` ; sinon un modèle sort — celui dont le départ laisse le
    PLUS d'items communs aux autres (à égalité, celui qui en a mesuré le moins, puis la clé) —, et l'on
    recommence tant qu'il en reste deux. `anchors` : les modèles qui ne sortent qu'après tous les
    autres (les modèles dont c'est la tâche principale, `model_selector._measured_alongside`) — un
    généraliste mesuré sur d'autres paires ne fait pas sortir le spécialiste (revérification à neuf du
    2026-12-25 : le critère « le moins d'items, puis l'ordre alphabétique » pouvait l'écarter, et avec
    lui tous les généralistes). `([], [])` quand aucun couple n'atteint le plancher."""
    keys = sorted(members)
    sets = {k: set(members[k]) for k in keys}
    anchored = set(anchors or ())
    while len(keys) >= 2:
        names = set.intersection(*(sets[k] for k in keys))
        if len(names) >= MIN_PAIRED_ITEMS:
            return keys, sorted(names)
        movable = [k for k in keys if k not in anchored] or keys
        leaving = max(movable, key=lambda k: (
            len(set.intersection(*(sets[o] for o in keys if o != k))), -len(sets[k]), k))
        keys = [k for k in keys if k != leaving]
    return [], []


def _scale_of(row) -> tuple:
    return row.metric, row.protocol, row.direction


def _with_shared_notes(base, model_keys) -> list:
    """`[(clé, ligne)]` — les lignes de mesure de chaque modèle demandé : les siennes ; et, sur une échelle
    (métrique, protocole) où il n'a RIEN, celles du MÊME modèle servi par un autre fournisseur
    (`cloud_models.served_elsewhere` ; décision de Fabien, 2026-12-27 : la note d'un modèle sert aussi au même
    modèle servi ailleurs ; une version locale compressée garde la sienne). Jamais un mélange : la note de
    deux fournisseurs réunis ne serait celle d'aucun, et changerait la population où il se classe (relecteur
    neuf du même jour). Quand plusieurs jumeaux ont une note, celui qui a mesuré le plus d'items, puis la plus
    récente. Un modèle LOCAL non compressé en est un jumeau comme un autre (« distant ou local »). Rien ne
    s'écrit : le partage est une lecture."""
    from .cloud_models import served_elsewhere
    keys = list(dict.fromkeys(model_keys))
    pairs = [(r.model_key, r) for r in base.filter(model_key__in=keys)]
    twins = served_elsewhere(keys, base.order_by().values('model_key'))
    if not twins:
        return pairs

    held: Dict[str, Dict[tuple, list]] = {}
    for key, row in pairs:
        held.setdefault(key, {}).setdefault(_scale_of(row), []).append(row)
    for row in base.filter(model_key__in=set().union(*twins.values()) - set(keys)):
        held.setdefault(row.model_key, {}).setdefault(_scale_of(row), []).append(row)

    def measured_items(rows):
        return sum(len((r.detail or {}).get(PER_ITEM_KEY) or ()) or 1 for r in rows)

    for key, others in twins.items():
        own = held.get(key) or {}
        for scale in sorted({scale for o in others for scale in held.get(o) or ()} - set(own), key=repr):
            holder = max(sorted(o for o in others if scale in (held.get(o) or {})),
                         key=lambda o: (measured_items(held[o][scale]),
                                        max(row.measured_at for row in held[o][scale])))
            pairs += [(key, row) for row in held[holder][scale]]
    return pairs


def _one_key_per_note(pairs) -> Dict[tuple, str]:
    """`{(échelle, clé): clé qui la représente}` — les modèles qui lisent exactement les MÊMES lignes sur une
    échelle (un modèle et ses jumeaux, `_with_shared_notes`) n'y font qu'UN : comptés chacun, ils
    gonfleraient la population d'un rang, et un modèle seul mesuré se comparerait à lui-même. Le
    représentant est celui qui a la mesure, s'il est demandé ; sinon le premier par ordre de clé."""
    read: Dict[tuple, set] = {}
    owners = set()
    for key, row in pairs:
        read.setdefault((_scale_of(row), key), set()).add(row.pk)
        if row.model_key == key:
            owners.add((_scale_of(row), key))
    chosen: Dict[tuple, str] = {}
    for (scale, key), pks in sorted(read.items(), key=lambda kv: (kv[0] not in owners, repr(kv[0]))):
        chosen.setdefault((scale, frozenset(pks)), key)
    return {(scale, key): chosen[(scale, frozenset(pks))] for (scale, key), pks in read.items()}


def internal_scores(model_keys: Optional[Iterable[str]] = None,
                    family: str = '', usage: str = '', common: bool = False,
                    anchors=(), group: str = '') -> Dict[str, List[dict]]:
    """Les échelles internes de chaque modèle mesuré : `{model_key: [échelle, …]}`.

    `family` (2026-12-06) : ajoute, pour chaque ligne qui range ses items par familles
    (`FAMILIES_KEY`), l'échelle restreinte aux items de CETTE famille — même nom d'échelle, marquée
    `family` ; sans elle, rien ne change pour les autres lecteurs. La sélection lit celle de la
    famille demandée (`model_selector._internal_values`). Une ligne dont tous les items sont d'UNE
    famille (`sole_family`, décision B1 du 2026-12-21) ne rend que cette part, demandée ou non :
    jamais la ligne entière.
    `usage` (2026-12-19, M5 marche 2) : de même, l'échelle restreinte aux lignes dont la référence
    vient d'un jeu qui sert cet usage, marquée `usage:<usage>` (`USAGE_TAG`).

    Une échelle : `{scale, metric, protocol, direction, value, items, references,
    reference_set, reference_words, unit, requirement, family, measured_until, population, rank}` —
    `requirement` : la capacité que la mesure départage (`detail['requirement']`), '' sinon ; `rank` (1 = le
    meilleur) et `population` ne valent que parmi les modèles mesurés sur EXACTEMENT les mêmes
    références ; `rank` est None quand le modèle y est seul. `reference_set` NOMME ce jeu de
    références (empreinte courte) : deux échelles de même nom ne se comparent que s'il est égal —
    c'est ce que la sélection vérifie (`model_selector._internal_values`, 2026-10-14). Un modèle
    jamais mesuré est absent du dict.
    `common` (2026-12-24, décision de Fabien : « comparaison sur les phrases communes ») : une ligne
    de banc (`PER_ITEM_KEY`) qui déclare son espace d'items (`ITEM_SPACE_KEY` : jeu et juge) se compare
    aux lignes de la même échelle et du même espace sur les items que TOUS ont mesurés (`common_items`,
    `anchors` : les modèles qui y sortent en dernier) —
    une note FLORES+ de 28 paires et une de 2 paires, sur les phrases de ces 2 paires. L'échelle est
    alors calculée sur ces seuls items, et `common_items` en dit le nombre. Un modèle dont les items
    ne recoupent pas assez ceux des autres garde son échelle entière, comme sans `common`. Le tirage
    le demande (`model_selector._internal_values`, `_measured_alongside`) ; les pages, non : elles
    disent la note de chaque modèle sur toute sa population.
    `group` (2026-12-25, décision de Fabien : « la comparaison devrait se faire par couple de
    langues ») : ajoute, à côté de la part de `family`, sa part restreinte aux items de ce groupe
    (`group_family` : les phrases `en-pl/…` de la note de traduction), marquée `<famille>/<groupe>`
    — comparée elle aussi sur ses items communs. La sélection la lit avant la famille entière
    (`model_selector._internal_values`). Plusieurs groupes (une liste) : une part par groupe — la
    paire, puis ses replis (`measures.group_fallbacks`, la même langue cible, décision 5 du même jour).
    Un modèle sans mesure à lui lit celle du même modèle servi ailleurs (`_with_shared_notes`,
    2026-12-27) : `measured_on` nomme alors qui a été mesuré ([] pour ses propres mesures), et `note_of`
    est la clé commune à ceux qui lisent la même note — un seul modèle pour un rang, une population, un
    tirage. Sans `model_keys`, seuls sortent les modèles mesurés eux-mêmes.
    """
    import hashlib
    from wama.common.models import ResultEvaluation
    from wama.common.services.result_evaluation import EXTERNAL_PREFIX

    rows = (ResultEvaluation.objects.exclude(model_key='')
            .exclude(model_key__startswith=EXTERNAL_PREFIX)
            .exclude(value__isnull=True))

    groups: Dict[tuple, dict] = {}

    def add(model_key, metric, protocol, direction, part_family, reference, errors, length,
            detail, rows_seen, common_count=None):
        key = (model_key, metric, protocol, direction, part_family)
        g = groups.setdefault(key, {'errors': 0, 'reference_words': 0, 'items': set(),
                                    'references': set(), 'measured_until': None})
        # Flottants : une échelle de diarisation (`der`) compte des SECONDES, pas des mots — son
        # `reference_words` est alors une durée (l'unité voyage dans `detail['unit']`).
        g['errors'] += errors
        g['reference_words'] += length
        g['unit'] = detail.get('unit') or g.get('unit') or 'word'
        # La CAPACITÉ que la mesure départage (2026-12-01) : les mètres d'une profondeur, quand
        # la même tâche a aussi une mesure de l'ordre — le tirage qui l'exige lit celle-ci.
        g['requirement'] = detail.get('requirement') or g.get('requirement') or ''
        g['references'].add(reference)
        if common_count is not None:
            g['common_items'] = common_count
        for identity, measured_at in rows_seen:
            g['items'].add(identity)
            if g['measured_until'] is None or measured_at > g['measured_until']:
                g['measured_until'] = measured_at

    serving = _UsageRows(usage)
    grouped_parts = [group_family(family, g)
                     for g in ([group] if isinstance(group, str) else list(group or ()))]
    rows = rows.only('model_key', 'metric', 'protocol', 'direction', 'object_type',
                     'object_id', 'app', 'reference_sha256', 'reference_name', 'detail', 'measured_at')
    pairs = ([(r.model_key, r) for r in rows] if model_keys is None
             else _with_shared_notes(rows, model_keys))
    stands_for = _one_key_per_note(pairs)
    measured_on: Dict[tuple, set] = {}
    for key, r in pairs:
        measured_on.setdefault((_scale_of(r), key), set()).add(r.model_key)
    # Une note lue par plusieurs clés se calcule UNE fois, sous celle qui la représente.
    pairs = [(key, r) for key, r in pairs if stands_for[(_scale_of(r), key)] == key]
    rows = [r for _key, r in pairs]
    mixed = _mixed_populations(rows) if common else set()
    # (métrique, protocole, sens, part, espace) → {modèle: {'items', 'parts', 'detail', 'rows'}} — les
    # parts d'une ligne comparable sur ses items communs, gardées jusqu'à connaître les autres modèles.
    spaced: Dict[tuple, Dict[str, dict]] = {}
    for own_key, r in pairs:
        detail = r.detail or {}
        per_item = detail.get(PER_ITEM_KEY)
        per_item = per_item if isinstance(per_item, dict) else None
        # La ligne entière, et — `family` demandée — la part de ses items qui en sont. Une ligne
        # MONO-famille (`sole_family`, décision B1) ne rend que sa famille, demandée ou non.
        only = sole_family(detail)
        whole = ('', r.reference_sha256, float(detail.get('errors') or 0),
                 float(detail.get('reference_length') or 0), per_item)
        parts = [] if only else [whole]
        for wanted in dict.fromkeys(f for f in (*grouped_parts, family, only) if f):
            items = _family_items(detail, wanted)
            if items:
                counts = [(float(c[0] or 0), float(c[1] or 0)) for c in items.values()]
                parts.append((wanted, f'{r.reference_sha256}:{wanted}',
                              sum(e for e, _n in counts), sum(n for _e, n in counts), items))
        # — et, `usage` demandé, la ligne entière quand sa référence sert cet usage.
        if not only and serving and serving.serves(r.reference_name):
            tag = usage_tag(usage)
            parts.append((tag, f'{r.reference_sha256}:{tag}', whole[2], whole[3], per_item))
        space = (_declared_space(detail)
                 if per_item and (r.metric, r.protocol, r.direction) in mixed else '')
        seen = ((r.app, r.object_type, r.object_id), r.measured_at)
        for part_family, reference, errors, length, items in parts:
            if space and items:
                member = spaced.setdefault(
                    (r.metric, r.protocol, r.direction, part_family, space), {}).setdefault(
                    own_key, {'items': {}, 'parts': [], 'detail': detail, 'rows': []})
                for name, counts in items.items():
                    try:
                        e, n = float(counts[0] or 0), float(counts[1] or 0)
                    except (TypeError, ValueError, IndexError):
                        continue
                    total = member['items'].setdefault(str(name), [0.0, 0.0])
                    total[0] += e
                    total[1] += n
                member['parts'].append((reference, errors, length, detail, seen))
                member['rows'].append(seen)
                continue
            add(own_key, r.metric, r.protocol, r.direction, part_family, reference, errors,
                length, detail, [seen])

    # Les lignes d'un même espace déclaré : sur leurs items communs ; un modèle qui ne les recoupe pas assez
    # garde ses parts entières, comme sans `common`.
    for (metric, protocol, direction, part_family, space), members in spaced.items():
        kept, names = common_items(
            {k: m['items'] for k, m in members.items()},
            {stands_for.get(((metric, protocol, direction), a), a) for a in anchors or ()})
        shared = (f'{SPACE_TAG}{space}:' + hashlib.sha256('\n'.join(names).encode('utf-8'))
                  .hexdigest()[:16]) if kept else ''
        for model_key, member in members.items():
            if model_key in kept:
                add(model_key, metric, protocol, direction, part_family, shared,
                    sum(member['items'][n][0] for n in names),
                    sum(member['items'][n][1] for n in names), member['detail'], member['rows'],
                    common_count=len(names))
                continue
            for reference, errors, length, detail, seen in member['parts']:
                add(model_key, metric, protocol, direction, part_family, reference, errors,
                    length, detail, [seen])

    scales: Dict[str, List[dict]] = {}
    peers: Dict[tuple, list] = {}  # (échelle, famille, jeu de références) → [(valeur, échelle)]
    for (model_key, metric, protocol, direction, part_family), g in groups.items():
        if not g['reference_words']:
            continue
        entry = {'scale': scale_name(metric, protocol), 'metric': metric, 'protocol': protocol,
                 'direction': direction,
                 'value': round(g['errors'] / g['reference_words'], 4),
                 'items': len(g['items']), 'references': len(g['references']),
                 'reference_set': hashlib.sha256(
                     '\n'.join(sorted(str(r) for r in g['references'])).encode('utf-8')
                 ).hexdigest()[:16],
                 'reference_words': round(g['reference_words'], 1),
                 # 'word' | 'character' | 'second' — ce que compte `reference_words`.
                 'unit': g.get('unit') or 'word',
                 # La capacité que la mesure départage, '' sinon (`model_selector._internal_values`).
                 'requirement': g.get('requirement') or '',
                 # La famille d'items que l'échelle restreint, '' pour la ligne entière.
                 'family': part_family,
                 'measured_until': g['measured_until'].isoformat(),
                 # Le nombre d'items COMMUNS sur lesquels l'échelle est calculée (`common`), None
                 # pour une échelle sur toute la population du modèle.
                 'common_items': g.get('common_items'),
                 'population': 1, 'rank': None}
        scales.setdefault(model_key, []).append(entry)
        peers.setdefault((entry['scale'], part_family, frozenset(g['references'])),
                         []).append(entry)

    for group in peers.values():
        if len(group) < 2:
            continue
        lower_is_better = group[0]['direction'] == 'lower'
        ordered = sorted(group, key=lambda e: e['value'], reverse=not lower_is_better)
        for position, entry in enumerate(ordered, start=1):
            entry['population'] = len(group)
            entry['rank'] = position

    # Chaque clé qui lit une note en reçoit l'échelle, rang compris, et dit sur qui elle a été mesurée.
    shared: Dict[str, List[dict]] = {}
    for (scale, key), standing in stands_for.items():
        for e in scales.get(standing) or ():
            if (e['metric'], e['protocol'], e['direction']) == scale:
                shared.setdefault(key, []).append({
                    **e, 'note_of': standing, 'measured_on': sorted(measured_on[(scale, key)] - {key})})
    for entries in shared.values():
        entries.sort(key=lambda e: e['scale'])
    return shared


#: Le détail d'une ligne qui porte ses ITEMS (un banc : une ligne par modèle, ses images dedans) —
#: `{nom de l'item: [erreurs, longueur]}`. Sans lui, la ligne EST l'item (une card du transcriber).
PER_ITEM_KEY = 'per_item'


def item_measures(model_keys: Iterable[str], metric: str, protocol: str,
                  direction: str, family: str = '',
                  common: bool = False) -> Dict[str, Dict[tuple, List[float]]]:
    """Les mesures d'une échelle, ITEM par ITEM : `{model_key: {item: [erreurs, longueur]}}`.

    L'item se nomme par sa RÉFÉRENCE — l'empreinte de la ligne (`reference_sha256`), et le nom de
    l'item quand la ligne en porte plusieurs (`PER_ITEM_KEY`) : deux modèles mesurés sur la même
    référence ont donc le même item, ce qui permet de les APPARIER (`indistinguishable_pairs`).
    Deux lignes d'un modèle sur la même référence (deux cards du même fichier) s'additionnent.
    `family` : les seuls items de cette famille (`FAMILIES_KEY`) ; une ligne qui ne la range pas
    n'en a aucun. Une famille `usage:<usage>` (`USAGE_TAG`) : les lignes entières dont la référence
    sert cet usage.
    `common` (2026-12-24) : l'item d'une ligne de banc dont la référence vient d'un jeu déclaré se
    nomme par l'espace qu'elle DÉCLARE (`SPACE_TAG`, `ITEM_SPACE_KEY`) au lieu de l'empreinte — deux populations du même
    jeu partagent alors leurs items communs (`internal_scores(common=True)`).
    Un distant sans mesure à lui lit celle de son jumeau, comme `internal_scores` (`_with_shared_notes`)."""
    from wama.common.models import ResultEvaluation

    rows = (ResultEvaluation.objects.filter(metric=metric, protocol=protocol, direction=direction)
            .exclude(value__isnull=True).only('model_key', 'metric', 'protocol', 'direction',
                                              'reference_sha256', 'reference_name', 'detail',
                                              'measured_at'))
    pairs = _with_shared_notes(rows, model_keys)
    serving = (_UsageRows(family[len(USAGE_TAG):]) if family.startswith(USAGE_TAG) else None)
    spaced = common and bool(_mixed_populations([r for _key, r in pairs]))
    measures: Dict[str, Dict[tuple, List[float]]] = {}
    for own_key, r in pairs:
        detail = r.detail or {}
        if serving is not None:
            if not serving.serves(r.reference_name):
                continue
            per_item = detail.get(PER_ITEM_KEY)
        else:
            if not family and sole_family(detail):
                continue                # une ligne mono-famille ne compte pas entière (B1)
            per_item = _family_items(detail, family) if family else detail.get(PER_ITEM_KEY)
            if family and not per_item:
                continue
        if isinstance(per_item, dict) and per_item:
            space = _declared_space(detail) if spaced else ''
            origin = f'{SPACE_TAG}{space}' if space else r.reference_sha256
            parts = {(origin, str(name)): counts for name, counts in per_item.items()}
        else:
            parts = {(r.reference_sha256,): [detail.get('errors'), detail.get('reference_length')]}
        own = measures.setdefault(own_key, {})
        for item, counts in parts.items():
            try:
                errors, length = float(counts[0] or 0), float(counts[1] or 0)
            except (TypeError, ValueError, IndexError):
                continue
            total = own.setdefault(item, [0.0, 0.0])
            total[0] += errors
            total[1] += length
    return measures


#: Items COMMUNS en deçà desquels deux modèles ne se départagent pas (`dominance`) : le bootstrap
#: apparié n'a presque rien à rééchantillonner, et sur un seul item son intervalle est un POINT —
#: donc « disjoint » par construction. Mesuré le 2026-12-19 : 247 des 278 paires « moins bonnes »
#: de la base réelle ne reposaient que sur un item (une ligne de banc sans ses images).
MIN_PAIRED_ITEMS = 5


def dominance(model_keys: Iterable[str], cost) -> Dict[str, dict]:
    """Les modèles DOMINÉS du lot — `{clé: {'by', 'measures': [{metric, protocol, items, low,
    high}]}}` (`WAMA_QUALITE §10.13`, décision 6 ; règle de dominance du 2026-11-12, §0).

    X est dominé par Y quand, sur CHAQUE échelle ET chaque USAGE où les deux sont mesurés ensemble,
    ils partagent au moins `MIN_PAIRED_ITEMS` items et l'intervalle apparié de leur différence est
    entièrement du côté de Y (un usage partagé sur trop peu d'items ne tranche pas : pas de
    dominance), et que Y ne coûte pas plus : `cost(x, y)` rend True quand le coût de
    Y est connu et ne dépasse pas celui de X (la vitesse apprise, sinon la mémoire — la décision de
    l'appelant ; un coût inconnu ne domine pas). Un cas où les deux sont INDISCERNABLES, ou où X
    fait mieux, suffit à ne pas le dire dominé. Parmi plusieurs Y, celui qui partage le plus d'items.

    L'USAGE d'un item est celui que déclare le jeu de sa référence (M5 : `measures.dataset_of_reference`
    puis `usage_of`) — deux jeux de même usage se comparent ensemble ; un jeu qui n'en déclare pas
    reste à part, sous son nom ; une référence sans jeu, à part aussi ('') : meilleur en réunion
    n'est pas meilleur en entretien."""
    from wama.common.catalog.measures import dataset_of_reference, usage_label
    from wama.common.models import ResultEvaluation
    from wama.common.services.datasets import manifests
    from wama.common.services.result_evaluation import EXTERNAL_PREFIX
    from wama_data.functions.uncertainty.resampling import paired_rate_difference

    keys = sorted(set(model_keys))
    rows = (ResultEvaluation.objects.filter(model_key__in=keys)
            .exclude(model_key__startswith=EXTERNAL_PREFIX).exclude(value__isnull=True))
    scales = set(rows.values_list('metric', 'protocol', 'direction').distinct().order_by())
    corpus = manifests()
    usage_of_reference = {sha: usage_label(dataset_of_reference(name, corpus), corpus)
                          for sha, name in rows.values_list('reference_sha256', 'reference_name')
                          .distinct().order_by()}
    measured: Dict[str, Dict[tuple, dict]] = {}
    for metric, protocol, direction in scales:
        for key, items in item_measures(keys, metric, protocol, direction).items():
            for item, counts in items.items():
                usage = usage_of_reference.get(item[0], '')
                measured.setdefault(key, {}).setdefault(
                    (metric, protocol, direction, usage), {})[item] = counts
    out: Dict[str, dict] = {}
    for x in keys:
        found = []
        for y in keys:
            if y == x or x not in measured or y not in measured:
                continue
            verdicts = []
            for scale, items_x in measured[x].items():
                common = sorted(set(items_x) & set(measured[y].get(scale) or {}))
                if not common:
                    continue
                if len(common) < MIN_PAIRED_ITEMS:
                    # Mesurés ensemble sur cet usage, mais trop peu pour trancher : rien ne dit que
                    # Y y fait mieux, donc pas de dominance (mesuré le 2026-12-19 : sans cette règle,
                    # Whisper Large-v3 sortait dominé sur le seul FLEURS, SUMM-RE et CFPP sautés).
                    verdicts = None
                    break
                interval = paired_rate_difference(
                    [(*items_x[i], *measured[y][scale][i]) for i in common])
                if interval is None:
                    verdicts = None
                    break
                low, high = interval
                worse = low > 0 if scale[2] == 'lower' else high < 0
                if not worse:
                    verdicts = None
                    break
                verdicts.append({'metric': scale[0], 'protocol': scale[1], 'usage': scale[3],
                                 'items': len(common), 'low': round(low, 4), 'high': round(high, 4)})
            if verdicts and cost(x, y):
                found.append((sum(v['items'] for v in verdicts), y, verdicts))
        if found:
            _items, by, verdicts = max(found, key=lambda f: (f[0], f[1]))
            out[x] = {'by': by, 'measures': verdicts}
    return out


def indistinguishable_pairs(model_keys: Iterable[str], metric: str, protocol: str,
                            direction: str, family: str = '', common: bool = False) -> set:
    """Les paires de modèles que l'échelle ne DISTINGUE pas — `{frozenset({clé_a, clé_b})}`.

    La règle décidée pour comparer deux modèles mesurés sur les mêmes références (`WAMA_QUALITE
    §4`, précisions du 2026-11-12 ; `family` : sur les seuls items de cette famille, 2026-12-06) :
    le BOOTSTRAP APPARIÉ de la différence, item par item
    (`wama_data.functions.uncertainty`) ; un intervalle qui contient 0 dit « même qualité ». Une
    paire ne se juge que sur ses items COMMUNS, et seulement s'ils sont exactement les mêmes des
    deux côtés (la règle de population d'`internal_scores`) — sinon elle n'est pas dite égale.
    `common` (2026-12-24, la comparaison sur les items communs d'un même espace déclaré) : les lignes
    d'un espace d'items — population différente ou non — se jugent sur les items que TOUS les modèles de `model_keys`
    partagent — ceux sur lesquels `internal_scores(common=True)` a calculé leur rang (revérification à
    neuf du 2026-12-25 : jugée sur les items de la seule paire, l'égalité ne parlait pas des mêmes
    phrases que le classement) —, au moins `MIN_PAIRED_ITEMS`."""
    from wama_data.functions.uncertainty import indistinguishable

    keys = list(model_keys)
    measures = item_measures(keys, metric, protocol, direction, family, common=common)
    spaced = [{i for i in measures[k] if str(i[0]).startswith(SPACE_TAG)} for k in keys if measures.get(k)]
    everyone = set.intersection(*spaced) if common and spaced else set()
    pairs = set()
    for position, key_a in enumerate(keys):
        for key_b in keys[position + 1:]:
            items_a, items_b = measures.get(key_a) or {}, measures.get(key_b) or {}
            if not items_a:
                continue
            shared = set(items_a)
            # Une ligne qui déclare son espace se juge sur les items du RANG — même quand la paire a
            # la même population (relecture à neuf du 2026-12-25 : deux généralistes complets et un
            # traducteur à 8 paires, classés sur 8 paires, se disaient égaux sur 28).
            if common and any(str(i[0]).startswith(SPACE_TAG) for i in shared):
                shared = everyone
                if len(shared) < MIN_PAIRED_ITEMS:
                    continue
            elif shared != set(items_b):
                continue
            rows = [(*items_a[item], *items_b[item]) for item in sorted(shared)]
            if _remembered_verdict(rows, indistinguishable):
                pairs.add(frozenset((key_a, key_b)))
    return pairs


#: Durée de vie du verdict d'égalité gardé (`_remembered_verdict`) : les mêmes items, les mêmes
#: comptes rendent toujours le même verdict (bootstrap à graine fixée) — seule la place compte.
VERDICT_TTL = 7 * 24 * 3600


def _remembered_verdict(rows, judge) -> bool:
    """Le verdict de `judge(rows)`, gardé au cache sous l'EMPREINTE des items comparés (2026-12-25 :
    les tirages refont sans cesse les mêmes comparaisons, et le bootstrap de dizaines de milliers de
    phrases coûtait plusieurs secondes par paire). Une mesure qui change change l'empreinte : rien de
    périmé n'est relu. Sans cache joignable, le verdict se calcule."""
    import hashlib
    from wama_data.functions.uncertainty.resampling import judge_signature
    # Le juge fait partie de la clé (relecture à neuf : un réglage du bootstrap changé ne relit pas
    # les verdicts d'avant).
    key = 'iq:tie:' + hashlib.sha256(repr((judge_signature(), rows)).encode('utf-8')).hexdigest()
    try:
        from django.core.cache import cache
        known = cache.get(key)
    except Exception:
        cache, known = None, None
    if known is not None:
        return bool(known)
    verdict = bool(judge(rows))
    if cache is not None:
        try:
            cache.set(key, int(verdict), VERDICT_TTL)
        except Exception:
            pass
    return verdict
