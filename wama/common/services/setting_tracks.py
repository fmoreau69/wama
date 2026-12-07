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

À L'ÉCRAN (marche 2) : une piste de réglage est une piste de marques à gestes (`KEY_GESTURES`, rangés
sur place par `edit_track`), dite à l'aperçu par `face_entries`.

ENREGISTRER pendant la lecture (marche 3, 2026-12-07) : une passe Touch, Latch ou Write se pose par
le même geste, `record` (`RECORD`), joué par `setting_tracks.recorded`.

LA VITESSE DE LECTURE, un réglage COMMUN (décisions de Fabien du 2026-12-07, `ROUTE §10.7`
« appliquer ») : toute card qui montre une vidéo ou un son, quelle que soit son app, peut faire
varier la vitesse à laquelle on la LIT — déclarée UNE fois ici (`playback_param`), offerte par la
même règle (`trackable`), passée par la même porte (`_gated`). Aucun process ne l'honore : c'est
l'axe de la page qui la lit (`PLAYBACK`, `axis.setSpeedTrack`), donc aucune photo de process ne
change (`AppPipeline.tracks_of` ne lit que `ProcessSpec.over_time`). Une piste automatique tirée
d'un alignement d'impulsions (`pulse_speed_track`, monde Data) y entre avec l'origine `auto`.

⏳ Pas encore (`ROUTE §10.7.15`) : la piste d'un LOT (une durée par fichier : à trancher), les
contrôleurs.
"""
from __future__ import annotations

import logging

from wama.common.services.process_runs import address
from wama.common.utils import setting_tracks as tracks_brick

logger = logging.getLogger(__name__)


def _app_of(item_or_app) -> str:
    return item_or_app if isinstance(item_or_app, str) else item_or_app._meta.app_label


#: Les natures de média (`app_registry.category_of_path`) qui ont un AXE DE TEMPS.
TIMED = ('video', 'audio')


def timed(item) -> bool:
    """La card a-t-elle un AXE DE TEMPS où poser des images clés ? Non quand elle n'emploie que des
    images — la nature de ses fichiers (`file_references.card_files`, les lignes d'entrée
    `port_fields.input_rows`) ; oui sinon : une vidéo, un son, ou rien de lisible qui l'exclue."""
    from wama.common.app_registry import category_of_path
    from wama.common.utils.file_references import card_files
    from wama.common.utils.port_fields import input_rows
    try:
        paths = [rel for _field, rel in card_files(item)]
        paths += [getattr(row.file, 'name', '') or '' for row in input_rows(item)]
    except Exception:
        return True
    natures = {category_of_path(path) for path in paths if path} - {None, ''}
    return not natures or bool(natures & set(TIMED))


#: Comment se lit la vitesse de lecture : par l'AXE de la page, pas par un process.
PLAYBACK = 'playback'
#: Le réglage commun de vitesse de lecture.
PLAYBACK_SPEED = 'playback_speed'
_PLAYBACK_PARAM = None


def playback_param():
    """Le réglage COMMUN de vitesse de lecture (`Param`), déclaré une fois : un multiple de la vitesse
    choisie, borné à ce qu'un média joue en l'entendant (`WamaAxis.TEMPO_SPEED`, 0,25–4)."""
    global _PLAYBACK_PARAM
    if _PLAYBACK_PARAM is None:
        from wama.common.utils.param_schema import Param
        _PLAYBACK_PARAM = Param(
            PLAYBACK_SPEED, 'number', label='Vitesse de lecture', default=1.0, min=0.25, max=4.0,
            step=0.01, unit='×', over_time=True,
            help="La vitesse à laquelle on LIT ce média, au fil de son temps : × la vitesse choisie au "
                 "transport. Elle ne change aucun résultat.")
    return _PLAYBACK_PARAM


def plays(item) -> bool:
    """La card MONTRE-t-elle une vidéo ou un son (la nature d'au moins un de ses fichiers, la règle
    de `timed`) — un fichier RANGÉ dans les médias (`media_marks.stored_rel`, la règle des pistes
    d'un fichier) ? Non quand on ne peut pas le lire : la vitesse de lecture ne s'offre qu'à coup sûr."""
    from wama.common.app_registry import category_of_path
    from wama.common.utils.file_references import card_files
    from wama.common.utils.media_marks import stored_rel
    from wama.common.utils.port_fields import input_rows
    try:
        paths = [rel for _field, rel in card_files(item)]
        paths += [getattr(row.file, 'name', '') or '' for row in input_rows(item)]
        return any(category_of_path(rel) in TIMED for rel in map(stored_rel, paths) if rel)
    except Exception:
        return False


def base_of(item, name: str):
    """La valeur du réglage `name` avant sa première image clé : celle de la card, sinon (un réglage
    commun que la card ne porte pas, la vitesse de lecture) le défaut de sa déclaration."""
    from wama.common.utils.param_schema import _pget
    from wama.common.utils.port_fields import element_value
    value = element_value(item, name)
    return _pget(param_of(_app_of(item), name), 'default') if value is None else value


def offered_settings(item) -> dict:
    """Les réglages dont une piste s'OFFRE sur la card — `trackable`, sur une card qui a un axe de
    temps (`timed`) : la règle UNE fois, pour l'aperçu (`face_entries`), la page d'édition
    (`surface_views._setting_tracks_url`), l'assistant et la route d'action des marques
    (`media_marks.card_tracks`, `edit_track`). Une image n'a rien à placer dans le temps : un
    process qui honore un réglage y lit pourtant une piste posée par la route des pistes (sa seule
    image, à 0 s — `trackable`, marche 1)."""
    allowed = trackable(item)
    return allowed if allowed and timed(item) else {}


def whole(item, name: str) -> bool:
    """Le réglage `name` de la card est-il un champ ENTIER du modèle ? Il reçoit alors l'entier le plus
    proche de la courbe (`setting_tracks.rounded`) — ce que la glu passe au process
    (`task_skeleton._setting_base`) et ce que l'écran montre (`face_entries`)."""
    from django.db import models
    try:
        return isinstance(item._meta.get_field(name), models.IntegerField)
    except Exception:
        return False


def trackable(item_or_app) -> dict:
    """`{réglage: comment le process l'honore}` des réglages qui PEUVENT recevoir une piste — dans
    une app (son nom), ou sur une card (l'élément : seuls les process de son domaine comptent) —
    déclarés `over_time` au schéma ET
    honorés par un process du pipeline ; et, sur une card qui montre une vidéo ou un son (`plays`), la
    vitesse de lecture commune, lue par l'axe (`PLAYBACK`). `{}` sans aucun."""
    item = None if isinstance(item_or_app, str) else item_or_app
    out = _honoured(item_or_app)
    if item is not None and PLAYBACK_SPEED not in out and plays(item):
        out[PLAYBACK_SPEED] = PLAYBACK
    return out


def _honoured(item_or_app) -> dict:
    """Les réglages qu'un PROCESS du pipeline honore dans le temps et que le schéma laisse varier."""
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
    return playback_param() if name == PLAYBACK_SPEED else None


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
        converted.append(dict(key, value=_gated(param, name, key.get('value'))))
    shaped = tracks_brick.normalize_keys(converted)
    if shaped:
        SettingTrack.objects.update_or_create(**address(item), name=name,
                                              defaults={'keys': shaped})
    else:
        SettingTrack.objects.filter(**address(item), name=name).delete()
    _release(item)
    return shaped


def _gated(param, name: str, value):
    """`value` passée par la porte du réglage : illisible ou hors des choix = REFUSÉE
    (`refuse_unreadable`, `SettingsRefused`), puis convertie et bornée par le schéma
    (`coerce_schema_values` : un « 75 » lu dans un champ devient le nombre 75). None passe tel quel."""
    from wama.common.utils.param_schema import coerce_schema_values, refuse_unreadable
    if value is None or param is None:
        return value
    refuse_unreadable([param], {name: value})
    return coerce_schema_values([param], {name: value}).get(name, value)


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


#: La clé d'une piste de réglage parmi les pistes de marques d'une card : `setting:<réglage>`.
TRACK_PREFIX = 'setting:'
#: Les gestes d'une piste de réglage (`catalog/marks.GESTURES`) : poser une image clé (`add`), la
#: retirer (`delete`), l'amener à un autre instant (`move`), changer sa valeur ou sa forme (`label`,
#: des attributs posés). Ceux de la page d'édition, de la ligne de temps d'un aperçu et de l'assistant.
KEY_GESTURES = ('add', 'delete', 'label', 'move')
#: Le geste d'une PASSE ENREGISTRÉE pendant la lecture (marche 3, 2026-12-07) : la plage `start` →
#: `end` et `set` = `{origin: le mode (Touch, Latch, Write), samples: [[temps, valeur], …]}` — joué
#: par `setting_tracks.recorded`. Pas un outil de la ligne de temps (il ne s'offre pas parmi
#: `KEY_GESTURES`) : la page d'édition le pose quand une passe se referme, l'assistant peut l'écrire.
RECORD = 'record'
RECORD_DETAILS = ('start', 'end', 'set')


def owns(key) -> bool:
    """La clé de piste `key` est-elle celle d'une piste de réglage ?"""
    return isinstance(key, str) and key.startswith(TRACK_PREFIX)


def name_of(key: str) -> str:
    """Le réglage d'une clé de piste de réglage (`setting:blur_ratio` → `blur_ratio`)."""
    return key[len(TRACK_PREFIX):] if owns(key) else ''


def _bounds(param):
    """`(min, max)` numériques et distincts du réglage, ce que l'échelle d'INTENSITÉ d'une piste
    demande (`marks.INTENSITY`) ; None sans eux (une plage, un choix)."""
    from wama.common.utils.param_schema import _pget
    low, high = _pget(param, 'min'), _pget(param, 'max')
    if not all(tracks_brick._is_number(v) for v in (low, high)) or low == high:
        return None
    return low, high


def marks_tracks(item, tracks: dict = None, offered: bool = False, allowed: dict = None) -> tuple:
    """Les pistes de réglage de la card dites au lecteur des MARQUES (`catalog/marks.py`, pistes
    « dites sur place ») : une piste d'événements par réglage, clé `setting:<réglage>`, libellé du
    schéma, chaque image clé une marque (`time`, `origin`) qui garde sa valeur, sa forme et ses
    poignées — colorée par sa valeur entre les bornes du réglage quand il en a (`intensity`).
    `marks.read_tracks(card, tracks=marks_tracks(card))` les lit comme toute piste. `tracks` : les
    pistes déjà lues (sinon celles de la card). `offered` : aussi une piste VIDE pour chaque réglage
    qui peut varier sur cette card (`offered_settings`) — où poser la première image clé (la zone
    temporelle de l'aperçu, la page d'édition). Une piste d'un réglage qui peut varier porte ses
    gestes (`KEY_GESTURES`, rangés sur place : `marks.IN_PLACE`) ; une autre se regarde seulement.
    `allowed` : `offered_settings(item)` déjà lu."""
    from wama.common.catalog.data_types import DataType
    from wama.common.catalog.marks import IN_PLACE, INTENSITY, Track
    from wama.common.utils.param_schema import _pget
    tracks = tracks_of(item) if tracks is None else tracks
    app = _app_of(item)
    allowed = offered_settings(item) if allowed is None else allowed
    names = set(tracks or {}) | (set(allowed) if offered else set())
    out = []
    for name in sorted(names):
        keys = list((tracks or {}).get(name) or ())
        param = param_of(app, name)
        bounds = _bounds(param)
        shown = {'color_by': 'value', 'scale': INTENSITY, 'steps': bounds} if bounds else {}
        editing = {'gestures': KEY_GESTURES, 'edits': IN_PLACE} if name in allowed else {}
        out.append(Track(key=f'{TRACK_PREFIX}{name}', label=_pget(param, 'label') or name,
                         source=lambda _card, keys=keys: keys, kind=DataType.EVENTS,
                         attributes=('value', 'shape', 'handles'), origin_field='origin',
                         **shown, **editing))
    return tuple(out)


def face_entries(item) -> list:
    """Les pistes de réglage de la card dans l'INDEX des pistes d'une face de son aperçu (la zone
    temporelle, `media_marks.card_face_marks`) — une par réglage qui peut varier sur cette card,
    VIDE comprise : ce que la piste dit d'elle (`marks.describe`), son nombre d'images clés, si la
    card peut y poser un geste (`editable`), et ce qu'un écran a à savoir pour la dessiner en
    COURBE et en poser (`setting` : le réglage, sa valeur de la card — avant la première image
    clé —, ses bornes et son pas, s'il reçoit un entier (`whole`), comment le process l'honore, les formes du passage et leurs
    libellés). `[]` sans réglage qui varie : aucune lecture de la table."""
    from wama.common.catalog.marks import describe
    from wama.common.services.revisions import json_safe
    from wama.common.utils.param_schema import _pget
    allowed = offered_settings(item)
    if not allowed:
        return []
    held = tracks_of(item)
    app = _app_of(item)
    out = []
    for track in marks_tracks(item, held, offered=True, allowed=allowed):
        name = name_of(track.key)
        param = param_of(app, name)
        out.append({
            'key': track.key, **describe(track), 'count': len(held.get(name) or ()),
            **({'editable': True} if name in allowed else {}),
            'setting': {
                'name': name, 'base': json_safe(base_of(item, name)),
                # La piste que l'AXE de la page lit lui-même (la vitesse de lecture) : ses images
                # clés viennent avec l'index, la zone les pose sur l'axe sans les demander.
                **({'keys': list(held.get(name) or ())} if allowed.get(name) == PLAYBACK else {}),
                'type': _pget(param, 'type'), 'min': _pget(param, 'min'),
                'max': _pget(param, 'max'), 'step': _pget(param, 'step'),
                'whole': whole(item, name),
                'honoured': allowed.get(name, ''),
                'shapes': [[shape, tracks_brick.SHAPE_LABELS[shape]] for shape in tracks_brick.SHAPES],
            },
        })
    return out


def _as_key(mark: dict) -> dict:
    """Une marque de la piste rejouée redevenue image clé : son instant, sa valeur, sa forme, ses
    poignées, son origine — une image clé qu'un geste de la MAIN a touchée devient une image clé posée
    à la main (`ADDED`) : changer une valeur automatique ou enregistrée, c'est la reprendre."""
    key = {name: mark[name] for name in ('time', 'value', 'shape', 'handles', 'origin')
           if mark.get(name) is not None}
    if mark.get('touched'):
        key['origin'] = tracks_brick.ADDED
    if key.get('shape') != 'bezier':
        key.pop('handles', None)
    return key


def edit_track(item, key: str, gesture: str, mark=None, *, user=None, **details) -> dict:
    """Pose UN GESTE sur la piste de réglage `key` de la card — le geste d'une marque
    (`catalog/marks`, le même moteur que les pistes des fichiers : `extend_edits` le contrôle,
    `apply_edits` le joue) fait sur ses images clés, puis la piste rangée par `set_track` (chaque
    valeur passe la porte des réglages). Une piste de réglage se range SUR PLACE : aucune liste de
    gestes n'est gardée, ce qui s'est fait se lit sur la piste — d'où aucun « défaire » ; `reset`
    retire la piste (le réglage redevient sa valeur de la card).
      • `add` : à l'instant `time` ; sans valeur dite, celle que le réglage a À CET INSTANT (la piste
        ou la valeur de la card) — poser une image clé fige ce qu'on voit ;
      • `label` : `set` = `{value?, shape?, handles?}` ; une forme `bezier` sans poignées part de
        celles de `ease` ;
      • `move` : `to` ; `delete` ;
      • `record` (`RECORD`) : une passe ENREGISTRÉE pendant la lecture, `start`, `end` et `set` =
        `{origin: mode, samples}` — la plage remplacée par ce qui a été lu (`setting_tracks.recorded`,
        les bornes posées sur la grille du réglage).
    Appelée par `media_marks.edit_card_track` (la route d'action des marques, l'outil
    `edit_item_marks` de l'assistant), le droit de modifier la card jugé avant. Rend ce qu'elle rend
    (`count` : le nombre d'images clés). Lève `media_marks.EditRefused`, sans rien avoir changé."""
    from django.db import transaction

    from wama.common.catalog import marks
    from wama.common.utils import media_marks
    from wama.common.utils.param_schema import applicable_value
    name = name_of(key)
    allowed = offered_settings(item)
    if name not in allowed:
        raise media_marks.EditRefused(f"La piste « {key} » ne varie pas sur cette card.")
    if gesture == media_marks.UNDO:
        raise media_marks.EditRefused(f"La piste « {key} » se range telle quelle : reposer l'image "
                                      f"clé, ou retirer la piste (`reset`).")
    wanted = RECORD_DETAILS if gesture == RECORD else marks.EDIT_DETAILS.get(gesture, ())
    asked = {k: v for k, v in details.items() if k in wanted and v is not None and v != ''}
    with transaction.atomic():
        type(item).objects.select_for_update().filter(pk=item.pk).first()
        _release(item)
        current = track_of(item, name)
        if gesture == media_marks.RESET:
            kept = []
        elif gesture == RECORD:
            values = asked.get('set') if isinstance(asked.get('set'), dict) else {}
            param = param_of(_app_of(item), name)
            try:
                # Une valeur LUE dans un champ (« 75 ») passe la porte du réglage avant d'entrer
                # dans la piste : un nombre se mélange, un texte serait tenu.
                # Trop de valeurs : la brique le refuse en le disant, sans les passer une à une.
                raw = list(values.get('samples') or ())
                read = raw if len(raw) > tracks_brick.MAX_SAMPLES else [
                    [sample[0], _gated(param, name, sample[1])]
                    if isinstance(sample, (list, tuple)) and len(sample) == 2 else
                    dict(sample, value=_gated(param, name, sample.get('value')))
                    if isinstance(sample, dict) else sample
                    for sample in raw]
                kept = tracks_brick.recorded(
                    current, asked.get('start'), asked.get('end'), read,
                    values.get('origin'), base=base_of(item, name),
                    snap=lambda value: applicable_value(param, value))
            except ValueError as refused:
                raise media_marks.EditRefused(str(refused))
        else:
            if gesture not in KEY_GESTURES:
                raise media_marks.EditRefused(f"La piste « {key} » ne permet pas « {gesture} » "
                                              f"({', '.join(KEY_GESTURES)}).")
            track = next(t for t in marks_tracks(item, {name: current}) if t.key == key)
            values = dict(asked.get('set') or {})
            if gesture == 'add':
                at = asked.get('time')
                if 'value' not in values and tracks_brick._is_number(at):
                    # La valeur lue sur la courbe, posée sur la grille du réglage (un pas depuis `min`) :
                    # une valeur CALCULÉE, que la porte refuserait entre deux crans.
                    values['value'] = applicable_value(
                        param_of(_app_of(item), name),
                        tracks_brick.value_at(current, at, base_of(item, name)))
                asked['set'] = values
            elif gesture == 'label' and values.get('shape') == 'bezier' and 'handles' not in values:
                target = current[mark] if isinstance(mark, int) and 0 <= mark < len(current) else {}
                values['handles'] = target.get('handles') or list(tracks_brick.EASING_HANDLES['ease'])
                asked['set'] = values
            try:
                edits = marks.extend_edits(track, current, [], gesture, mark, **asked)
            except marks.InvalidEdit as refused:
                raise media_marks.EditRefused(str(refused))
            shown, _reports = marks.apply_edits(track, current, edits)
            kept = [_as_key(one) for one in shown]
        try:
            keys = set_track(item, name, kept)
        except ValueError as refused:
            raise media_marks.EditRefused(str(refused))
    if user is not None:
        from wama.common.services.access_requests import record_collaborator_gesture
        record_collaborator_gesture(user, item, 'regle', detail={'track': key, 'gesture': gesture})
    return {'track': key, 'gesture': gesture, 'edits': 0, 'count': len(keys), 'masked': 0,
            'skipped': []}


def forget(item) -> int:
    """La card disparaît : ses pistes aussi. Rend le nombre de lignes retirées."""
    from wama.common.models import SettingTrack
    deleted, _detail = SettingTrack.objects.filter(**address(item)).delete()
    _release(item)
    return deleted
