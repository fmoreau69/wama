"""
Les PISTES DES RÉGLAGES d'une card — ses images clés, rangées et relues (`WAMA_APP_GENERATION_ROUTE
§10.7.15` ①, 2026-12-06). La doctrine (formes du passage, valeur à l'instant t, tranches) vit dans la
brique pure `common/utils/setting_tracks.py` ; ici, la table (`SettingTrack`) et ce qui la relie
aux DÉCLARATIONS.

QUI PEUT AVOIR UNE PISTE. Un réglage que le schéma laisse varier (`Param.over_time`) ET qu'un
process du pipeline de l'app honore (`ProcessSpec.over_time` : image par image ou par tranches) —
les deux moitiés, sinon aucune piste n'est proposée : on ne promet jamais une variation qu'un moteur
ignorerait sans un mot (`trackable`). Pour UNE card, seuls comptent les process de son DOMAINE
(`ProcessSpec.domains`, une donnée fixe de la card) : une card de document de l'Anonymizer n'a pas
de flou à faire varier. Les autres jugements d'un process (modèle choisi, contenu) peuvent changer :
ils ne retirent rien (la règle d'`inapplicable_settings`). Aucun nom d'app ni de réglage n'est écrit ici.

UNE VALEUR passe la porte de TOUS les réglages reçus (`param_schema.refuse_unreadable`, puis les
bornes de `coerce_schema_values`) : une valeur illisible est REFUSÉE en le disant, jamais remplacée
par le défaut.

UNE ligne par (card, réglage) ; aucune ligne : le réglage est sa valeur de la card. La ligne suit la
DUPLICATION (`copy`) et part avec la card (`forget`, appelé par `release_card_files` ; balayage des
orphelins par `process_runs.forget_orphans`). Une table absente (migration pas encore passée) se lit
comme « aucune piste » : la file se rend, la tâche joue la valeur de la card.

Une VERSION de la card garde ses pistes (`revisions.keep_version` → `kept['tracks']`), les montre
(`item_at` pose `process_pipeline.TRACKS_MEMO`) et les rend à la reprise (`restore`).

Une piste est une piste de MARQUES (`catalog/marks.py`) : `marks_tracks` la dit au lecteur commun
(`marks.read_tracks(card, tracks=…)`), événements `time` + `origin`, la valeur en attribut.

⏳ Pas encore (`ROUTE §10.7.15`) : la piste d'un LOT (une durée par fichier : à trancher), l'écran.
"""
from __future__ import annotations

import logging

from wama.common.services.process_runs import address
from wama.common.utils import setting_tracks as tracks_brick

logger = logging.getLogger(__name__)


def _app_of(item_or_app) -> str:
    return item_or_app if isinstance(item_or_app, str) else item_or_app._meta.app_label


def trackable(item_or_app) -> dict:
    """`{réglage: comment le process l'honore}` des réglages qui PEUVENT recevoir une piste — dans
    une app (son nom), ou sur une card (l'élément : seuls les process de son domaine comptent) —
    déclarés `over_time` au schéma ET honorés par un process du pipeline. `{}` sans aucun."""
    from wama.common.services.process_pipeline import AppPipeline, app_pipeline
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    app = _app_of(item_or_app)
    pipeline = app_pipeline(app)
    if pipeline is None:
        return {}
    item = None if isinstance(item_or_app, str) else item_or_app
    honoured = {}
    for spec in pipeline.specs:
        if not spec.over_time or (item is not None and not AppPipeline.in_domain(spec, item)):
            continue
        for name, how in dict(spec.over_time).items():
            honoured.setdefault(name, how)
    if not honoured:
        return {}
    varying = set()
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            if _pget(param, 'over_time'):
                varying.add(_pget(param, 'name'))
    return {name: how for name, how in honoured.items() if name in varying}


def param_of(app: str, name: str):
    """Le réglage `name` tel que le schéma de l'app le déclare (`Param` ou son dict) ; None."""
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            if _pget(param, 'name') == name:
                return param
    return None


def tracks_by_item(items):
    """`{pk (texte): {réglage: images clés}}` des cards de `items` (même modèle) qui ont posé une
    piste — UNE requête. None si la lecture échoue (table absente) : chacune lira alors la sienne."""
    from wama.common.models import SettingTrack
    items = [i for i in items if getattr(i, 'pk', None) is not None]
    if not items:
        return {}
    meta = items[0]._meta
    try:
        rows = SettingTrack.objects.filter(
            app=meta.app_label, object_type=meta.object_name,
            object_id__in=[str(i.pk) for i in items]).values_list('object_id', 'name', 'keys')
        found = {}
        for object_id, name, keys in rows:
            if keys:
                found.setdefault(object_id, {})[name] = keys
        return found
    except Exception:
        logger.warning("[setting_tracks] pistes de %s illisibles", meta.label, exc_info=True)
        return None


def tracks_of(item) -> dict:
    """`{réglage: images clés}` de la card ; `{}` sans piste, sans identifiant ou sans table. Ce que
    l'élément RETIENT d'abord (`process_pipeline.TRACKS_MEMO` : la fenêtre d'une page, ou la VERSION
    montrée par `revisions.item_at`, qui porte les siennes et jamais celles d'aujourd'hui)."""
    from wama.common.services.process_pipeline import TRACKS_MEMO
    held = getattr(item, '__dict__', {}).get(TRACKS_MEMO)
    if held is not None:
        return dict(held)
    if getattr(item, 'pk', None) is None:
        return {}
    return (tracks_by_item([item]) or {}).get(str(item.pk), {})


def track_of(item, name: str) -> list:
    """Les images clés du réglage `name` de la card ; `[]` sans piste."""
    return list(tracks_of(item).get(name) or [])


def set_track(item, name: str, keys) -> list:
    """La card porte désormais les images clés `keys` pour son réglage `name` — chaque valeur passée
    par la porte des réglages reçus (`refuse_unreadable` : illisible ou hors des choix = REFUSÉE,
    `SettingsRefused`), bornée par le schéma (`coerce_schema_values`), puis normalisées
    (`setting_tracks.normalize_keys`). Une liste vide retire la piste : le réglage redevient sa
    valeur de la card. Lève `ValueError` en le disant : réglage qui ne varie pas pour cette card (les
    réglages qui le peuvent sont nommés), image clé illisible. Rend les images clés gardées."""
    from wama.common.models import SettingTrack
    from wama.common.utils.param_schema import coerce_schema_values, refuse_unreadable
    app = _app_of(item)
    allowed = trackable(item)
    if name not in allowed:
        said = ', '.join(sorted(allowed)) or 'aucun'
        raise ValueError(f"le réglage « {name} » ne varie pas dans le temps pour cette card de {app} "
                         f"(réglages qui le peuvent : {said})")
    param = param_of(app, name)
    converted = []
    for key in keys or ():
        if not isinstance(key, dict):
            raise ValueError("une image clé est un objet {time, value, shape}")
        value = key.get('value')
        if value is not None and param is not None:
            refuse_unreadable([param], {name: value})
            value = coerce_schema_values([param], {name: value}).get(name, value)
        converted.append(dict(key, value=value))
    shaped = tracks_brick.normalize_keys(converted)
    if shaped:
        SettingTrack.objects.update_or_create(**address(item), name=name,
                                              defaults={'keys': shaped})
    else:
        SettingTrack.objects.filter(**address(item), name=name).delete()
    _release(item)
    return shaped


def _release(item) -> None:
    """Oublie la piste retenue par la fenêtre d'une page (`process_pipeline.TRACKS_MEMO`)."""
    from wama.common.services.process_pipeline import TRACKS_MEMO
    item.__dict__.pop(TRACKS_MEMO, None)


def copy(source_item, target_item) -> int:
    """La copie d'une card (`duplicate_instance`) porte les mêmes pistes que sa source. Rend le
    nombre de pistes recopiées. Ne lève jamais."""
    from wama.common.models import SettingTrack
    try:
        copied = 0
        for row in SettingTrack.objects.filter(**address(source_item)):
            SettingTrack.objects.update_or_create(**address(target_item), name=row.name,
                                                  defaults={'keys': row.keys})
            copied += 1
        _release(target_item)
        return copied
    except Exception:
        logger.warning("[setting_tracks] pistes de %s non recopiées", address(source_item),
                       exc_info=True)
        return 0


def restore(item, tracks: dict) -> None:
    """La card reprend EXACTEMENT les pistes `tracks` (`{réglage: images clés}`, celles d'une version
    gardée) : les autres partent. Une version gardée avant les pistes n'en porte aucune : la card
    reprise n'en a plus — c'était son état."""
    from wama.common.models import SettingTrack
    SettingTrack.objects.filter(**address(item)).exclude(name__in=list(tracks or {})).delete()
    for name, keys in (tracks or {}).items():
        if keys:
            SettingTrack.objects.update_or_create(**address(item), name=name, defaults={'keys': keys})
        else:
            SettingTrack.objects.filter(**address(item), name=name).delete()
    _release(item)


def marks_tracks(item, tracks: dict = None) -> tuple:
    """Les pistes de réglage de la card dites au lecteur des MARQUES (`catalog/marks.py`, pistes
    « dites sur place ») : une piste d'événements par réglage, clé `setting:<réglage>`, libellé du
    schéma, chaque image clé une marque (`time`, `origin`) qui garde sa valeur, sa forme et ses
    poignées. `marks.read_tracks(card, tracks=marks_tracks(card))` les lit comme toute piste.
    `tracks` : les pistes déjà lues (sinon celles de la card)."""
    from wama.common.catalog.data_types import DataType
    from wama.common.catalog.marks import Track
    from wama.common.utils.param_schema import _pget
    tracks = tracks_of(item) if tracks is None else tracks
    app = _app_of(item)
    out = []
    for name in sorted(tracks or {}):
        keys = list(tracks[name] or ())
        out.append(Track(key=f'setting:{name}', label=_pget(param_of(app, name), 'label') or name,
                         source=lambda _card, keys=keys: keys, kind=DataType.EVENTS,
                         attributes=('value', 'shape', 'handles'), origin_field='origin'))
    return tuple(out)


def forget(item) -> int:
    """La card disparaît : ses pistes aussi. Rend le nombre de lignes retirées."""
    from wama.common.models import SettingTrack
    deleted, _detail = SettingTrack.objects.filter(**address(item)).delete()
    _release(item)
    return deleted
