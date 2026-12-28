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
le même geste, `write` (`WRITE`), joué par `setting_tracks.write_pass`.

L'AUTOMATION, piste par piste (2026-12-07, décisions de Fabien : le terme « Automation », les modes
par piste, « une piste + son historique ») :
  • le MODE (`SettingTrack.mode`, `utils/setting_tracks.AUTOMATION_MODES`) — en `off`, la courbe est
    gardée mais IGNORÉE : `tracks_by_item` ne la rend pas, le process lit la valeur de la card, l'axe
    une vitesse constante ; l'écran la montre grisée (`lines_of`, `face_entries`) ;
  • l'HISTORIQUE — la BASE d'avant le premier geste gardé (`SettingTrack.history['base']`), puis les
    gestes REJOUÉS dans l'ordre (le principe de la piste dérivée de `catalog/marks`) : `undo` /
    `redo`, et une nouvelle passe AUTOMATIQUE (`set_auto`) remplace la base sous les gestes de la
    main — un DÉCALAGE (`offset`, le « trim » des stations audio) reste un décalage. `keys` garde la
    courbe EFFECTIVE : tout ce qui la lit (process, axe, versions) ne change pas.
    ⚠ Depuis le 2026-12-09, les GESTES vivent dans l'historique de la CARD (`card_history`, cible
    `setting:<réglage>` — `WAMA_COLLABORATION §7.0bis`, une liste par card) : la piste n'en garde que
    sa base, et `rebuild` la reconstruit quand on défait ou rétablit, ici ou depuis toute la card.

LA VITESSE DE LECTURE, un réglage COMMUN (décisions de Fabien du 2026-12-07, `ROUTE §10.7`
« appliquer ») : toute card qui montre une vidéo ou un son, quelle que soit son app, peut faire
varier la vitesse à laquelle on la LIT — déclarée UNE fois ici (`playback_param`), offerte par la
même règle (`trackable`), passée par la même porte (`_gated`). Aucun process ne l'honore : c'est
l'axe de la page qui la lit (`PLAYBACK`, `axis.setSpeedTrack`), donc aucune photo de process ne
change (`AppPipeline.tracks_of` ne lit que `ProcessSpec.over_time`). Une piste automatique tirée
d'un alignement d'impulsions (`pulse_speed_track`, monde Data) y entre avec l'origine `auto`.

COPIER / COLLER une automation (2026-12-13, décisions de Fabien : deux boutons par piste, un geste
global par brique, des raccourcis ; « proportion des plages » ; au même instant par défaut, à la tête
de lecture au choix) : `clip_of` rend la copie d'une piste (toute, ou une plage), le presse-papier
commun du navigateur la garde (`wama-clipboard.js`), et le geste `paste` la pose sur une piste de
la même card ou d'une autre — de la même app ou non —, ses valeurs ramenées à la plage du réglage
cible. Une courbe se colle en REMPLAÇANT : la fusion est celle des pistes d'événements, à venir.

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


def card_natures(item) -> tuple:
    """`(natures de tous ses fichiers, natures de ses fichiers d'ENTRÉE)` de la card — UNE lecture
    de ses emplois (`media_marks.card_uses` : ses champs fichier et listes déclarées, les lignes de
    la table commune des entrées, chacun avec le port qui le reçoit — None pour un résultat). Ce que
    lisent `timed` et `plays`, deux prédicats sur la même lecture."""
    from wama.common.app_registry import category_of_path
    from wama.common.utils.media_marks import card_uses
    uses = card_uses(item, analysed=False)
    every = {category_of_path(use['rel']) for use in uses} - {None, ''}
    entered = {category_of_path(use['rel']) for use in uses if use['port'] is not None} - {None, ''}
    return every, entered


def timed(item, natures: tuple = None) -> bool:
    """La card a-t-elle un AXE DE TEMPS où poser des images clés ? Non quand elle n'emploie que des
    images ; oui sinon : une vidéo, un son, ou rien de lisible qui l'exclue. `natures` : ce que
    `card_natures` a déjà lu."""
    every = (natures or card_natures(item))[0]
    return not every or bool(every & set(TIMED))


#: Comment se lit la vitesse de lecture : par l'AXE de la page, pas par un process.
PLAYBACK = 'playback'
#: Le réglage commun de vitesse de lecture.
PLAYBACK_SPEED = 'playback_speed'
_PLAYBACK_PARAM = None


def playback_param():
    """Le réglage COMMUN de vitesse de lecture (`Param`), déclaré une fois : un multiple de la vitesse
    choisie, de 1/100 à 100 en échelle LOGARITHMIQUE, au pas fin (décisions de Fabien du 2026-12-14 :
    « les pas fins et les limites larges », un signal du monde Data se lit à n'importe quelle
    vitesse). Ses bornes sont celles que l'axe suit (`WamaAxis.SPEED_BOUNDS`, gardées égales par
    `tests_surfaces`) et que le transport offre ; un son, lui, se tait hors de ce qu'un média joue en
    l'entendant (`WamaAxis.MEDIA_MIN_RATE` – `MEDIA_MAX_RATE`), l'axe continue."""
    global _PLAYBACK_PARAM
    if _PLAYBACK_PARAM is None:
        from wama.common.utils.param_schema import Param
        _PLAYBACK_PARAM = Param(
            PLAYBACK_SPEED, 'number', label='Vitesse de lecture', default=1.0, min=0.01, max=100.0,
            step=0.0001, unit='×', scale='log', over_time=True,
            help="La vitesse à laquelle on LIT ce média, au fil de son temps : × la vitesse choisie au "
                 "transport, de 1/100 à 100. Un son se tait hors de 0,25 à 4 ; la lecture continue. "
                 "Elle ne change aucun résultat.")
    return _PLAYBACK_PARAM


def plays(item, natures: tuple = None) -> bool:
    """Un fichier d'ENTRÉE de la card est-il une vidéo ou un son, rangé dans les médias ? C'est lui
    que l'aperçu pose sur l'AXE (`preview_utils`, la face de l'entrée : `axis=shown == entered`) — un
    résultat seul (texte → vidéo) n'en a pas, la vitesse ne s'y poserait sur aucun axe (relevé de la
    revérification du 2026-12-07). Non quand on ne peut pas le lire : la vitesse de lecture ne
    s'offre qu'à coup sûr. `natures` : ce que `card_natures` a déjà lu."""
    return bool((natures or card_natures(item))[1] & set(TIMED))


def base_of(item, name: str):
    """La valeur du réglage `name` avant sa première image clé : celle de la card, sinon (un réglage
    commun que la card ne porte pas, la vitesse de lecture) le défaut de sa déclaration."""
    from wama.common.utils.param_schema import _pget
    from wama.common.utils.port_fields import element_value
    value = element_value(item, name)
    # Le défaut déclaré ne vaut que pour le réglage COMMUN, que la card ne porte pas : un réglage de
    # la card resté vide se lit vide, comme le lit la glu (`task_skeleton._setting_base`) — l'écran
    # et le process partent de la même valeur (relevé de la revérification du 2026-12-07).
    if value is None and name == PLAYBACK_SPEED:
        return _pget(playback_param(), 'default')
    return value


def offered_settings(item) -> dict:
    """Les réglages dont une piste s'OFFRE sur la card — `trackable`, sur une card qui a un axe de
    temps (`timed`) : la règle UNE fois, pour l'aperçu (`face_entries`), la page d'édition
    (`surface_views._setting_tracks_url`), l'assistant et la route d'action des marques
    (`media_marks.card_tracks`, `edit_track`). Une image n'a rien à placer dans le temps : un
    process qui honore un réglage y lit pourtant une piste posée par la route des pistes (sa seule
    image, à 0 s — `trackable`, marche 1)."""
    natures = card_natures(item)
    allowed = trackable(item, natures)
    return allowed if allowed and timed(item, natures) else {}


def whole(item, name: str) -> bool:
    """Le réglage `name` de la card est-il un champ ENTIER du modèle ? Il reçoit alors l'entier le plus
    proche de la courbe (`setting_tracks.rounded`) — ce que la glu passe au process
    (`task_skeleton._setting_base`) et ce que l'écran montre (`face_entries`)."""
    from django.db import models
    try:
        return isinstance(item._meta.get_field(name), models.IntegerField)
    except Exception:
        return False


def trackable(item_or_app, natures: tuple = None) -> dict:
    """`{réglage: comment le process l'honore}` des réglages qui PEUVENT recevoir une piste — dans
    une app (son nom), ou sur une card (l'élément : seuls les process de son domaine comptent) —
    déclarés `over_time` au schéma ET
    honorés par un process du pipeline ; et, sur une card dont un fichier d'ENTRÉE est une vidéo ou
    un son (`plays`), la vitesse de lecture commune, lue par l'axe (`PLAYBACK`). `{}` sans aucun.
    `natures` : ce que `card_natures` a déjà lu."""
    item = None if isinstance(item_or_app, str) else item_or_app
    out = _honoured(item_or_app)
    if item is not None and PLAYBACK_SPEED not in out and plays(item, natures):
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


_COLUMNS_READY = None


def _ready() -> bool:
    """Les colonnes du mode et de l'historique (`common/0062`) sont-elles en base ? Lu UNE fois par
    processus : le code neuf peut tourner avant la relance qui joue la migration (un worker recyclé)
    — il lit alors les pistes comme avant (toutes suivies) et refuse un geste d'historique en le
    disant, au lieu d'échouer sur une colonne absente."""
    global _COLUMNS_READY
    if _COLUMNS_READY is None:
        try:
            from django.db import connection

            from wama.common.models import SettingTrack
            with connection.cursor() as cursor:
                names = {c.name for c in connection.introspection.get_table_description(
                    cursor, SettingTrack._meta.db_table)}
            _COLUMNS_READY = {'mode', 'history'} <= names
        except Exception:
            return False
    return _COLUMNS_READY


def _not_ready():
    from wama.common.utils import media_marks
    return media_marks.EditRefused("Le mode et l'historique des pistes attendent la relance de WAMA "
                                   "(migration `common/0062`).")


def tracks_by_item(items):
    """`{pk (texte): {réglage: images clés}}` des cards de `items` (même modèle) dont une piste est
    SUIVIE — UNE requête ; une piste en mode `off` n'en est pas (le réglage reprend sa valeur de la
    card). None si la lecture échoue (table absente) : chacune lira alors la sienne."""
    from wama.common.models import SettingTrack
    items = [i for i in items if getattr(i, 'pk', None) is not None]
    if not items:
        return {}
    meta = items[0]._meta
    try:
        rows = SettingTrack.objects.filter(
            app=meta.app_label, object_type=meta.object_name,
            object_id__in=[str(i.pk) for i in items])
        if _ready():
            rows = rows.exclude(mode=tracks_brick.OFF)
        found = {}
        for object_id, name, keys in rows.values_list('object_id', 'name', 'keys'):
            if keys:
                found.setdefault(object_id, {})[name] = keys
        return found
    except Exception:
        logger.warning("[setting_tracks] pistes de %s illisibles", meta.label, exc_info=True)
        return None


def lines_of(item) -> dict:
    """`{réglage: {keys, mode, undo, redo}}` des pistes POSÉES de la card, QUEL QUE SOIT leur mode —
    ce qu'un écran montre (une piste en `off` garde sa courbe, grisée) : ses images clés, son mode
    d'automation, et combien de gestes on peut défaire et rétablir. `{}` sans piste ni table."""
    from wama.common.models import SettingTrack
    if getattr(item, 'pk', None) is None:
        return {}
    try:
        rows = SettingTrack.objects.filter(**address(item))
        if not _ready():
            return {name: {'keys': keys or [], 'mode': tracks_brick.READ, 'undo': 0, 'redo': 0}
                    for name, keys in rows.values_list('name', 'keys')}
        from wama.common.services import card_history
        steps = card_history.counts(item)
        out = {}
        for name, keys, mode in rows.values_list('name', 'keys', 'mode'):
            line = steps.get(f'{TRACK_PREFIX}{name}') or {}
            out[name] = {'keys': keys or [], 'mode': mode or tracks_brick.READ,
                         'undo': line.get('undo', 0), 'redo': line.get('redo', 0)}
        # Une piste dont la ligne est partie (vide, en lecture) peut garder des gestes à rétablir.
        for target, line in steps.items():
            name = name_of(target)
            if name and name not in out:
                out[name] = {'keys': [], 'mode': tracks_brick.READ,
                             'undo': line.get('undo', 0), 'redo': line.get('redo', 0)}
        return out
    except Exception:
        logger.warning("[setting_tracks] pistes de %s illisibles", address(item), exc_info=True)
        return {}


def shown_lines(item) -> dict:
    """Les pistes qu'un ÉCRAN montre (`lines_of`), sauf quand l'élément RETIENT les siennes
    (`process_pipeline.TRACKS_MEMO` : la VERSION montrée par `revisions.item_at` porte les siennes,
    jamais celles d'aujourd'hui) — alors celles-là, suivies, sans historique."""
    from wama.common.services.process_pipeline import TRACKS_MEMO
    held = getattr(item, '__dict__', {}).get(TRACKS_MEMO)
    if held is not None:
        return {name: {'keys': list(keys or []), 'mode': tracks_brick.READ, 'undo': 0, 'redo': 0}
                for name, keys in held.items()}
    return lines_of(item)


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


def _refuse_unknown(item, name: str) -> None:
    allowed = trackable(item)
    if name not in allowed:
        said = ', '.join(sorted(allowed)) or 'aucun'
        raise ValueError(f"le réglage « {name} » ne varie pas dans le temps pour cette card de "
                         f"{_app_of(item)} (réglages qui le peuvent : {said})")


def _gate_keys(item, name: str, keys) -> list:
    """Les images clés `keys` du réglage `name`, chaque valeur passée par la porte des réglages reçus
    (`refuse_unreadable` : illisible ou hors des choix = REFUSÉE, `SettingsRefused`), bornée par le
    schéma (`coerce_schema_values`), puis normalisées (`setting_tracks.normalize_keys`). Lève
    `ValueError` en le disant."""
    param = param_of(_app_of(item), name)
    converted = []
    for key in keys or ():
        if not isinstance(key, dict):
            raise ValueError("une image clé est un objet {time, value, shape}")
        converted.append(dict(key, value=_gated(param, name, key.get('value'))))
    return tracks_brick.normalize_keys(converted)


def _row(item, name: str):
    from wama.common.models import SettingTrack
    rows = SettingTrack.objects.filter(**address(item), name=name)
    if not _ready():
        rows = rows.only('id', 'keys')
    return rows.first()


def _base_of_row(item, name: str, row) -> list:
    """La BASE de la piste rangée `row` : la courbe d'avant ses gestes FAITS — celle que garde son
    historique (`history['base']`, absente quand elle est vide) ; sans geste fait dans l'historique
    de la card, la courbe qu'elle porte (il n'y a rien à rejouer dessus)."""
    from wama.common.services import card_history
    if row is None:
        return []
    if card_history.done(item, f'{TRACK_PREFIX}{name}'):
        held = (getattr(row, 'history', None) if _ready() else None) or {}
        return list(held.get('base') or [])
    return list(row.keys or [])


def _save(item, name: str, keys: list, base: list = None, mode: str = None) -> None:
    """Range la piste : sa courbe effective, sa base, son mode. La LIGNE ne part que quand il ne reste
    rien à en dire — ni image clé, ni base, ni mode autre que `read` : le réglage redevient sa valeur
    de la card (ses gestes, eux, restent dans l'historique de la card : on peut les rétablir)."""
    from wama.common.models import SettingTrack
    ready = _ready()
    if not keys and not base:
        kept_mode = mode
        if kept_mode is None and ready:
            kept_mode = SettingTrack.objects.filter(**address(item), name=name).values_list(
                'mode', flat=True).first()
        if not ready or kept_mode in (None, '', tracks_brick.READ):
            SettingTrack.objects.filter(**address(item), name=name).delete()
            _release(item)
            _followed(item)
            return
    defaults = {'keys': keys}
    if ready:
        defaults['history'] = {'base': list(base)} if base else None
        if mode is not None:
            defaults['mode'] = mode
    SettingTrack.objects.update_or_create(**address(item), name=name, defaults=defaults)
    _release(item)
    _followed(item)


def _followed(item) -> None:
    from wama.common.services import fork_follow
    fork_follow.changed(item)


def _base_kept(item, name: str) -> list:
    """La base GARDÉE de la piste (`history['base']`), `[]` sans elle — ce que `rebuild` rejoue."""
    row = _row(item, name)
    held = (getattr(row, 'history', None) if row is not None and _ready() else None) or {}
    return list(held.get('base') or [])


def _recorded(item, name: str, base: list, edit: dict, *, user=None, place: str = '') -> list:
    """Range le geste `edit` dans l'historique de la card (cible `setting:<réglage>`) et rend la base
    à garder : au-delà de `card_history.LIMIT` gestes faits sur la piste, les plus anciens se FONDENT dans
    la base (ils ne se défont plus). Table absente : le geste n'a pas d'historique — la courbe
    obtenue devient la base, aucun geste ne se rejouera sur une base qui le contient déjà."""
    from wama.common.services import card_history
    key = f'{TRACK_PREFIX}{name}'
    if card_history.record(item, key, edit, user=user, place=place) is None:
        return None
    for old in card_history.drop_oldest(item, key):
        base = _apply(item, name, base, old)
    return base


def rebuild(item, key: str, gestures: list) -> list:
    """La courbe de la piste `key` RECONSTRUITE : sa base rejouée par `gestures` (les gestes faits
    de l'historique de la card, dans l'ordre) — ce que fait défaire ou rétablir
    (`card_history._rebuild`). Rend la courbe rangée."""
    name = name_of(key)
    base = _base_kept(item, name)
    keys = _gate_keys(item, name, _replay(item, name, base, gestures))
    _save(item, name, keys, base)
    return keys


def set_track(item, name: str, keys, *, user=None, place: str = '') -> list:
    """La card porte désormais les images clés `keys` pour son réglage `name` — chaque valeur passée
    par la porte des réglages (`_gate_keys`). C'est un geste de l'HISTORIQUE (`replace`) : on peut le
    défaire. Une liste vide retire la courbe : le réglage redevient sa valeur de la card. Lève
    `ValueError` en le disant : réglage qui ne varie pas pour cette card (les réglages qui le peuvent
    sont nommés), image clé illisible. Rend les images clés gardées."""
    from django.db import transaction
    _refuse_unknown(item, name)
    shaped = _gate_keys(item, name, keys)
    with transaction.atomic():
        type(item).objects.select_for_update().filter(pk=item.pk).first()
        row = _row(item, name)
        if row is None and not shaped:
            return []
        base = _base_of_row(item, name, row)
        base = _recorded(item, name, base, {'gesture': REPLACE, 'keys': shaped}, user=user, place=place)
        _save(item, name, shaped, shaped if base is None else base)
    return shaped


def set_auto(item, name: str, produced) -> list:
    """La piste AUTOMATIQUE du réglage `name` (ce qu'une fonction vient de calculer : un nivellement,
    un alignement d'impulsions) devient la BASE de sa piste (`setting_tracks.with_auto` : ce qui y
    était posé à la main ou écrit pendant la lecture reste), puis les gestes de l'historique sont
    REJOUÉS dessus — un décalage reste un décalage, « assez de défaire ramène à l'automatique »
    (Fabien, 2026-12-07). Rend la courbe effective. Lève `ValueError` en le disant."""
    from django.db import transaction

    from wama.common.services import card_history
    _refuse_unknown(item, name)
    with transaction.atomic():
        type(item).objects.select_for_update().filter(pk=item.pk).first()
        row = _row(item, name)
        base = _gate_keys(item, name, tracks_brick.with_auto(_base_of_row(item, name, row), produced))
        keys = _gate_keys(item, name, _replay(item, name, base,
                                              card_history.done(item, f'{TRACK_PREFIX}{name}')))
        _save(item, name, keys, base)
    return keys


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
    """La copie d'une card (`duplicate_instance`) porte les mêmes pistes que sa source — leur mode et
    leur historique compris (on défait sur la copie ce qu'on aurait défait sur la source). Rend le
    nombre de pistes recopiées. Ne lève jamais."""
    from wama.common.models import SettingTrack
    try:
        copied = 0
        ready = _ready()
        rows = SettingTrack.objects.filter(**address(source_item))
        for row in (rows if ready else rows.only('id', 'name', 'keys')):
            extra = {'mode': row.mode, 'history': row.history} if ready else {}
            SettingTrack.objects.update_or_create(**address(target_item), name=row.name,
                                                  defaults={'keys': row.keys, **extra})
            copied += 1
        _release(target_item)
        return copied
    except Exception:
        logger.warning("[setting_tracks] pistes de %s non recopiées", address(source_item),
                       exc_info=True)
        return 0


def descend(source_item, target_item, name: str) -> None:
    """La piste `name` de l'originale devient celle de la version — courbe, mode, base —, ou part avec elle
    (`fork_follow`). L'historique de la cible descend à côté (`card_history.descend`)."""
    from wama.common.models import SettingTrack
    row = SettingTrack.objects.filter(**address(source_item), name=name).first()
    if row is None:
        SettingTrack.objects.filter(**address(target_item), name=name).delete()
    else:
        SettingTrack.objects.update_or_create(**address(target_item), name=name, defaults={
            'keys': row.keys, 'mode': row.mode, 'history': row.history})
    _release(target_item)


def bases_of(item) -> dict:
    """`{réglage: base}` des pistes de la card qui en gardent une (`history['base']`) — ce qu'une
    VERSION garde avec ses courbes pour que l'historique qu'elle emporte se rejoue à sa reprise
    (`WAMA_COLLABORATION §7.0bis`, étape 4). `{}` sans table ni base."""
    from wama.common.models import SettingTrack
    if not _ready() or getattr(item, 'pk', None) is None:
        return {}
    return {name: list(held['base']) for name, held in
            SettingTrack.objects.filter(**address(item)).values_list('name', 'history')
            if isinstance(held, dict) and held.get('base')}


def restore(item, tracks: dict, bases: dict = None) -> None:
    """La card reprend EXACTEMENT les pistes `tracks` (`{réglage: images clés}`, celles d'une version
    gardée) : les autres partent. Une version gardée avant les pistes n'en porte aucune : la card
    reprise n'en a plus — c'était son état. Une version garde les pistes SUIVIES (`tracks_of`) :
    reprise, chacune repart suivie (`read`). Les gestes de ces pistes quittent l'historique de la card
    tel qu'il est ; celui de la VERSION les remplace (`card_history.take`, étape 4 du 2026-12-12), et
    chaque piste reprend la BASE que la version a gardée (`bases`, `bases_of`) — c'est sur elle que
    ces gestes se rejouent. Une version gardée avant l'étape 4 n'a ni base ni historique : la courbe
    reprise est la base de son nouveau départ."""
    from wama.common.models import SettingTrack
    from wama.common.services import card_history
    card_history.forget(item, prefix=TRACK_PREFIX, version=0)
    SettingTrack.objects.filter(**address(item)).exclude(name__in=list(tracks or {})).delete()
    ready = _ready()
    for name, keys in (tracks or {}).items():
        if keys:
            base = (bases or {}).get(name)
            fresh = {'mode': tracks_brick.READ, 'history': {'base': list(base)} if base else None} \
                if ready else {}
            SettingTrack.objects.update_or_create(**address(item), name=name,
                                                  defaults={'keys': keys, **fresh})
        else:
            SettingTrack.objects.filter(**address(item), name=name).delete()
    _release(item)
    _followed(item)


#: La clé d'une piste de réglage parmi les pistes de marques d'une card : `setting:<réglage>`.
TRACK_PREFIX = 'setting:'
#: Les gestes d'une piste de réglage (`catalog/marks.GESTURES`) : poser une image clé (`add`), la
#: retirer (`delete`), l'amener à un autre instant (`move`), changer sa valeur ou sa forme (`label`,
#: des attributs posés). Ceux de la page d'édition, de la ligne de temps d'un aperçu et de l'assistant.
KEY_GESTURES = ('add', 'delete', 'label', 'move')
#: Le geste d'une PASSE ENREGISTRÉE pendant la lecture (marche 3, 2026-12-07) : la plage `start` →
#: `end` et `set` = `{origin: le mode (Touch, Latch, Write), samples: [[temps, valeur], …]}` — joué
#: par `setting_tracks.write_pass`. Pas un outil de la ligne de temps (il ne s'offre pas parmi
#: `KEY_GESTURES`) : la page d'édition le pose quand une passe se referme, l'assistant peut l'écrire.
WRITE = 'write'
WRITE_DETAILS = ('start', 'end', 'set')
#: Le DÉCALAGE d'une plage (2026-12-07, le « trim » des stations audio) : `start`, `end` (les deux
#: absents : toute la piste) et `set` = `{by: le décalage}` — joué par `setting_tracks.offset`.
OFFSET = 'offset'
OFFSET_DETAILS = ('start', 'end', 'set')
#: La courbe entière REMPLACÉE (la route des pistes, `set_track`) — un geste de l'historique.
REPLACE = 'replace'
#: Le MODE d'automation de la piste (`set` = `{mode}`, `utils/setting_tracks.AUTOMATION_MODES`) — un
#: état de la piste, pas un geste de sa courbe : il ne passe pas par l'historique.
MODE = 'mode'
#: Rétablir le dernier geste défait (le pendant de `media_marks.UNDO`).
REDO = 'redo'
#: COLLER une copie d'automation (2026-12-13) : `set` = `{clip}` — ce que `clip_of` a rendu — et
#: `start`, l'instant où elle se pose (absent : là où elle a été copiée, « au même instant »). Les
#: valeurs sont ramenées de la plage du réglage copié à celle de ce réglage (`rescaled`), passées par
#: sa porte, puis la courbe REMPLACÉE sur la durée copiée (`setting_tracks.paste`) — un geste de
#: l'historique, rangé avec les valeurs ramenées : il se rejoue sans relire le réglage d'origine.
PASTE = 'paste'
PASTE_DETAILS = ('start', 'set')
#: La NATURE d'une copie de piste de réglage dans le presse-papier commun (`wama-clipboard.js`).
CLIP_KIND = 'automation'


def clip_of(item, name: str, start=None, end=None) -> dict:
    """Ce qu'on COPIE de la piste du réglage `name` de la card (2026-12-13) — toute la piste, ou la
    courbe exacte de `start` à `end` (`setting_tracks.excerpt`), telle que l'écran la montre (une
    piste en `off` garde sa courbe) : `{kind, app, name, label, start, span, keys}`. `app` et `name`
    disent d'où vient la copie, et donc la PLAGE dont ses valeurs seront ramenées au collage ;
    `start` : l'instant copié (0 pour toute la piste), là où un collage « au même instant » la pose.
    Lève `ValueError` en le disant : réglage qui ne varie pas sur cette card, plage illisible, rien à
    copier."""
    from wama.common.utils.param_schema import _pget
    if name not in offered_settings(item):
        raise ValueError(f"la piste « {TRACK_PREFIX}{name} » ne varie pas sur cette card")
    keys = (shown_lines(item).get(name) or {}).get('keys') or []
    cut = tracks_brick.excerpt(keys, start, end, base_of(item, name))
    app = _app_of(item)
    return {'kind': CLIP_KIND, 'app': app, 'name': name,
            'label': _pget(param_of(app, name), 'label') or name,
            'start': 0.0 if start is None and end is None else float(start or 0.0), **cut}


def _pasted_keys(item, name: str, clip: dict) -> list:
    """Les images clés d'une copie `clip`, leurs valeurs ramenées PROPORTIONNELLEMENT de la plage
    du réglage d'où elles viennent (`clip.app`, `clip.name`, lu à sa déclaration) à celle du réglage
    `name` de la card (`setting_tracks.rescaled`), posées sur sa grille puis passées par sa porte.
    Une valeur qui ne se ramène pas (un choix copié d'un autre réglage) est refusée par la porte, en
    le disant. Lève `ValueError`."""
    from wama.common.utils.param_schema import applicable_value
    keys = clip.get('keys')
    if not isinstance(keys, list) or not keys:
        raise ValueError("Collage illisible : la copie n'a aucune image clé ({keys: [...]} attendu).")
    if len(keys) > tracks_brick.MAX_SAMPLES:
        raise ValueError(f"{len(keys)} images clés dans la copie : {tracks_brick.MAX_SAMPLES} au plus")
    target = param_of(_app_of(item), name)
    origin = param_of(str(clip.get('app') or ''), str(clip.get('name') or '')) if clip.get('name') else None
    source = _scaled_bounds(origin) if origin is not None else None
    bounds = _scaled_bounds(target)
    out = []
    for key in keys:
        if not isinstance(key, dict):
            raise ValueError("une image clé est un objet {time, value, shape}")
        value = tracks_brick.rescaled(key.get('value'), source, bounds)
        if value is not key.get('value'):        # une valeur CALCULÉE se pose sur la grille
            value = ({member: applicable_value(target, number) for member, number in value.items()}
                     if isinstance(value, dict) else applicable_value(target, value))
        out.append(dict(key, value=_gated(target, name, value)))
    return tracks_brick.normalize_keys(out)


def _replay(item, name: str, base: list, done: list) -> list:
    """La courbe : la base, puis chaque geste de l'historique REJOUÉ dans l'ordre. Un geste qui ne
    s'applique plus (sa cible a disparu d'une nouvelle base automatique) est passé — comme les
    gestes d'une piste dérivée (`catalog/marks.apply_edits`)."""
    from wama.common.catalog import marks
    keys, allowed = list(base or ()), None
    for edit in done:
        try:
            keys = _apply(item, name, keys, edit, allowed)
        except (ValueError, marks.InvalidEdit):
            logger.info("[setting_tracks] geste %s passé sur %s.%s", edit.get('gesture'),
                        address(item), name)
    return keys


def _apply(item, name: str, keys: list, edit: dict, allowed: dict = None) -> list:
    """La courbe `keys` après UN geste de l'historique. Lève `ValueError` en le disant."""
    from wama.common.catalog import marks
    from wama.common.utils import media_marks
    from wama.common.utils.param_schema import applicable_value
    gesture = edit.get('gesture')
    if gesture == media_marks.RESET:
        return []
    if gesture == REPLACE:
        return list(edit.get('keys') or ())
    param = param_of(_app_of(item), name)

    def snap(value):
        return applicable_value(param, value)
    values = edit.get('set') if isinstance(edit.get('set'), dict) else {}
    if gesture == WRITE:
        return tracks_brick.write_pass(keys, edit.get('start'), edit.get('end'),
                                       values.get('samples') or (), values.get('origin'),
                                       base=base_of(item, name), snap=snap)
    if gesture == OFFSET:
        return tracks_brick.offset(keys, edit.get('start'), edit.get('end'), values.get('by'),
                                   base=base_of(item, name), snap=snap)
    if gesture == PASTE:
        return tracks_brick.paste(keys, values.get('keys') or (), edit.get('start'), values.get('span'),
                                  base=base_of(item, name), snap=snap)
    if gesture in KEY_GESTURES and isinstance(edit.get('edit'), dict):
        track = next(t for t in marks_tracks(item, {name: keys},
                                             allowed=allowed if allowed is not None else {name: True})
                     if t.key == f'{TRACK_PREFIX}{name}')
        shown, _reports = marks.apply_edits(track, keys, [edit['edit']])
        return tracks_brick.normalize_keys([_as_key(one) for one in shown])
    raise ValueError(f"geste d'historique illisible ({gesture!r})")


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


def _scaled_bounds(param):
    """`(min, max, log)` : les bornes du réglage (`_bounds`) et son ÉCHELLE (`Param.scale`, "log"
    sur des bornes positives) — ce qu'une copie lit pour se ramener d'un réglage à l'autre
    (`setting_tracks.rescaled`). None sans bornes."""
    from wama.common.utils.param_schema import _pget
    bounds = _bounds(param)
    if bounds is None:
        return None
    return bounds + (_pget(param, 'scale') == 'log' and min(bounds) > 0,)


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
    `allowed` : `offered_settings(item)` déjà lu. Sans `tracks`, les pistes POSÉES quel que soit
    leur mode (`shown_lines`) : une piste en `off` garde sa courbe à l'écran."""
    from wama.common.catalog.data_types import DataType
    from wama.common.catalog.marks import IN_PLACE, INTENSITY, Track
    from wama.common.utils.param_schema import _pget
    if tracks is None:
        tracks = {name: line['keys'] for name, line in shown_lines(item).items()}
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
    allowed = offered_settings(item)
    if not allowed:
        return []
    lines = shown_lines(item)
    held = {name: line['keys'] for name, line in lines.items()}
    app = _app_of(item)
    out = []
    for track in marks_tracks(item, held, offered=True, allowed=allowed):
        name = name_of(track.key)
        out.append(face_entry(track, param_of(app, name), lines.get(name) or {}, base_of(item, name),
                              whole(item, name), allowed.get(name, ''), name in allowed))
    return out


def face_entry(track, param, line: dict, base, whole_value: bool, honoured: str, editable: bool) -> dict:
    """UNE piste de réglage dans l'index d'une face (`face_entries`) : `track` sa piste
    (`marks_tracks`), `param` son réglage, `line` sa ligne posée (`shown_lines` : images clés,
    mode, ce qu'elle peut défaire et rétablir), `base` sa valeur de la card, `whole_value` s'il reçoit
    un entier, `honoured` comment le process l'honore, `editable` si la card peut y poser un geste.
    Aussi celle que sert l'élément FICTIF du scénario de la vitesse (`ui_smoke_preview`)."""
    from wama.common.catalog.marks import describe
    from wama.common.services.revisions import json_safe
    from wama.common.utils.param_schema import _pget
    name = name_of(track.key)
    keys = line.get('keys') or ()
    mode = line.get('mode') or tracks_brick.READ
    return {
        'key': track.key, **describe(track), 'count': len(keys),
        # Ce que la piste peut défaire et rétablir dans l'historique de la card (`history`,
        # 2026-12-09) — la même clé que la piste d'un fichier (`media_marks.card_face_marks`).
        **({'editable': True, 'history': {'undo': line.get('undo', 0), 'redo': line.get('redo', 0)}}
           if editable else {}),
        'setting': {
            'name': name, 'base': json_safe(base),
            # Le MODE d'automation de la piste (2026-12-07) : son activation, au bout de sa ligne.
            'mode': mode,
            'modes': [[m, tracks_brick.AUTOMATION_LABELS[m]]
                      for m in tracks_brick.automation_modes(honoured == PLAYBACK)],
            # La piste que l'AXE de la page lit lui-même (la vitesse de lecture) : ses images
            # clés viennent avec l'index, la zone les pose sur l'axe sans les demander — vides
            # quand la piste est en `off` (l'axe joue alors à la vitesse choisie).
            **({'keys': list(keys) if mode != tracks_brick.OFF else []}
               if honoured == PLAYBACK else {}),
            'type': _pget(param, 'type'), 'min': _pget(param, 'min'),
            'max': _pget(param, 'max'), 'step': _pget(param, 'step'),
            # Son ÉCHELLE (2026-12-14) : "log", la courbe se dessine en logarithmique.
            'scale': _pget(param, 'scale') or '',
            'whole': whole_value,
            'honoured': honoured,
            # La NATURE de copie que la piste prend (2026-12-13) : la vue y offre Copier et Coller
            # (`wama-timeline.js`, `clipKindOf`), le presse-papier commun la range sous ce nom.
            'clip_kind': CLIP_KIND,
            'shapes': [[shape, tracks_brick.SHAPE_LABELS[shape]] for shape in tracks_brick.SHAPES],
        },
    }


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


def edit_track(item, key: str, gesture: str, mark=None, *, user=None, place: str = '',
               **details) -> dict:
    """Pose UN GESTE sur la piste de réglage `key` de la card — le geste d'une marque
    (`catalog/marks`, le même moteur que les pistes des fichiers : `extend_edits` le contrôle,
    `apply_edits` le joue) fait sur ses images clés, puis la courbe rangée (chaque valeur passe la
    porte des réglages). Chaque geste entre dans l'HISTORIQUE de la piste (2026-12-07, Fabien : « une
    piste + son historique ») : la base d'avant le premier geste et les gestes, rejoués — d'où
    `undo` (défaire le dernier) et `redo` (le rétablir).
      • `add` : à l'instant `time` ; sans valeur dite, celle que le réglage a À CET INSTANT (la piste
        ou la valeur de la card) — poser une image clé fige ce qu'on voit ;
      • `label` : `set` = `{value?, shape?, handles?}` ; une forme `bezier` sans poignées part de
        celles de `ease` ;
      • `move` : `to` ; `delete` ;
      • `write` (`WRITE`) : une passe ENREGISTRÉE pendant la lecture, `start`, `end` et `set` =
        `{origin: mode, samples}` — la plage remplacée par ce qui a été lu (`setting_tracks.write_pass`,
        les bornes posées sur la grille du réglage) ;
      • `offset` (`OFFSET`) : `set` = `{by}`, entre `start` et `end` (absents : toute la piste) — la
        courbe décalée dans la plage, inchangée hors d'elle (`setting_tracks.offset`) ;
      • `paste` (`PASTE`) : `set` = `{clip}` (`clip_of`), posée à `start` (absent : là où elle a été
        copiée) — ses valeurs ramenées à la plage de ce réglage, la courbe remplacée sur sa durée
        (`setting_tracks.paste`) ;
      • `reset` : la courbe retirée (le réglage redevient sa valeur de la card) — un geste comme un
        autre, qu'on peut défaire ;
      • `undo` / `redo` : défaire le dernier geste de la piste, rétablir son dernier défait — dans
        l'historique de la CARD (`card_history.step`, cible `key`) ; `confirm` pour le geste d'un
        autre compte ;
      • `mode` (`MODE`) : `set` = `{mode}` — le mode d'automation de la piste (`off` : la courbe
        gardée mais ignorée ; `offset`, la vitesse de lecture seule : la courbe multipliée par la
        consigne du transport — `utils/setting_tracks.automation_modes`), un état de la piste hors
        de l'historique.
    Appelée par `media_marks.edit_card_track` (la route d'action des marques, l'outil
    `edit_item_marks` de l'assistant), le droit de modifier la card jugé avant. Rend ce qu'elle rend
    (`count` : le nombre d'images clés ; `edits` : les gestes à défaire ; `mode`). Lève
    `media_marks.EditRefused`, sans rien avoir changé."""
    from django.db import transaction
    from django.utils import timezone

    from wama.common.catalog import marks
    from wama.common.utils import media_marks
    name = name_of(key)
    allowed = offered_settings(item)
    if name not in allowed:
        raise media_marks.EditRefused(f"La piste « {key} » ne varie pas sur cette card.")
    from wama.common.services import card_history
    ready = _ready()
    if gesture == MODE and not ready:
        raise _not_ready()
    if gesture in (media_marks.UNDO, REDO):
        # Défaire / rétablir SUR CETTE PISTE : le dernier de ses gestes dans l'historique de la card
        # (`card_history.step`, qui reconstruit la courbe par `rebuild`).
        card_history.step(item, redo=gesture == REDO, target=key, user=user,
                          confirm=bool(details.get('confirm')))
        return _answer(item, key, gesture, user)
    wanted = (WRITE_DETAILS if gesture == WRITE else OFFSET_DETAILS if gesture in (OFFSET, MODE)
              else PASTE_DETAILS if gesture == PASTE else marks.EDIT_DETAILS.get(gesture, ()))
    asked = {k: v for k, v in details.items() if k in wanted and v is not None and v != ''}
    values = dict(asked.get('set') or {}) if isinstance(asked.get('set'), dict) else {}
    with transaction.atomic():
        type(item).objects.select_for_update().filter(pk=item.pk).first()
        _release(item)
        row = _row(item, name)
        current = list(row.keys or []) if row is not None else []
        try:
            if gesture == MODE:
                mode = values.get('mode')
                modes = tracks_brick.automation_modes(allowed.get(name) == PLAYBACK)
                if mode not in modes:
                    raise media_marks.EditRefused(
                        f"Mode d'automation « {mode} » inconnu sur cette piste ({', '.join(modes)}).")
                held = (getattr(row, 'history', None) if row is not None else None) or {}
                _save(item, name, current, list(held.get('base') or []), mode)
            elif gesture == media_marks.RESET and not current:
                pass                                # retirer une piste vide ne fait rien
            else:
                base = _base_of_row(item, name, row)
                edit = _edit_of(item, name, key, current, gesture, mark, asked, values, allowed)
                keys = _gate_keys(item, name, _apply(item, name, current, edit, allowed))
                base = _recorded(item, name, base,
                                 dict(edit, on=timezone.now().isoformat(timespec='seconds'),
                                      by=getattr(user, 'username', '') or None),
                                 user=user, place=place)
                _save(item, name, keys, keys if base is None else base)
        except (ValueError, marks.InvalidEdit) as refused:
            raise media_marks.EditRefused(str(refused))
    return _answer(item, key, gesture, user)


def _answer(item, key: str, gesture: str, user) -> dict:
    """Ce que rend un geste sur une piste de réglage, une fois rangé — et la trace d'un collaborateur."""
    name = name_of(key)
    if user is not None:
        from wama.common.services.access_requests import record_collaborator_gesture
        record_collaborator_gesture(user, item, 'regle', detail={'track': key, 'gesture': gesture})
    line = lines_of(item).get(name) or {}
    return {'track': key, 'gesture': gesture, 'edits': line.get('undo', 0),
            'count': len(line.get('keys') or ()),
            'masked': 0, 'skipped': [], 'mode': line.get('mode') or tracks_brick.READ,
            'redo': line.get('redo', 0)}


def _edit_of(item, name: str, key: str, current: list, gesture: str, mark, asked: dict,
             values: dict, allowed: dict) -> dict:
    """Le geste demandé, RÉSOLU pour être rejoué tel quel : la valeur d'une image clé posée sans
    valeur, les valeurs lues d'une passe passées par la porte du réglage, le geste d'une marque
    contrôlé (`marks.extend_edits`, qui désigne sa cible par sa PLACE). Lève `EditRefused`."""
    from wama.common.catalog import marks
    from wama.common.utils import media_marks
    from wama.common.utils.param_schema import applicable_value
    if gesture == media_marks.RESET:
        return {'gesture': gesture}
    param = param_of(_app_of(item), name)
    if gesture == WRITE:
        # Une valeur LUE dans un champ (« 75 ») passe la porte du réglage avant d'entrer dans la
        # piste : un nombre se mélange, un texte serait tenu. Trop de valeurs : la brique le refuse
        # en le disant, sans les passer une à une.
        raw = list(values.get('samples') or ())
        read = raw if len(raw) > tracks_brick.MAX_SAMPLES else [
            [sample[0], _gated(param, name, sample[1])]
            if isinstance(sample, (list, tuple)) and len(sample) == 2 else
            dict(sample, value=_gated(param, name, sample.get('value')))
            if isinstance(sample, dict) else sample
            for sample in raw]
        return {'gesture': gesture, 'start': asked.get('start'), 'end': asked.get('end'),
                'set': {'origin': values.get('origin'), 'samples': read}}
    if gesture == OFFSET:
        by = values.get('by')
        try:
            by = float(by)
        except (TypeError, ValueError):
            raise media_marks.EditRefused(f"Décalage illisible ({by!r}) : un nombre est attendu.")
        return {'gesture': gesture, 'start': asked.get('start'), 'end': asked.get('end'),
                'set': {'by': by}}
    if gesture == PASTE:
        clip = values.get('clip')
        if not isinstance(clip, dict):
            raise media_marks.EditRefused("Collage illisible : `set` = {clip: la copie d'une piste} attendu.")
        at = asked.get('start', clip.get('start') or 0.0)
        return {'gesture': gesture, 'start': at,
                'set': {'keys': _pasted_keys(item, name, clip), 'span': clip.get('span'),
                        'from': {'app': clip.get('app'), 'name': clip.get('name')}}}
    if gesture not in KEY_GESTURES:
        raise media_marks.EditRefused(
            f"La piste « {key} » ne permet pas « {gesture} » "
            f"({', '.join(KEY_GESTURES + (WRITE, OFFSET, PASTE, media_marks.RESET, media_marks.UNDO, REDO, MODE))}).")
    track = next(t for t in marks_tracks(item, {name: current}, allowed=allowed) if t.key == key)
    if gesture == 'add':
        at = asked.get('time')
        if 'value' not in values and tracks_brick._is_number(at):
            # La valeur lue sur la courbe, posée sur la grille du réglage (un pas depuis `min`) :
            # une valeur CALCULÉE, que la porte refuserait entre deux crans.
            values['value'] = applicable_value(
                param, tracks_brick.value_at(current, at, base_of(item, name)))
        asked['set'] = values
    elif gesture == 'label' and values.get('shape') == 'bezier' and 'handles' not in values:
        target = current[mark] if isinstance(mark, int) and 0 <= mark < len(current) else {}
        values['handles'] = target.get('handles') or list(tracks_brick.EASING_HANDLES['ease'])
        asked['set'] = values
    edits = marks.extend_edits(track, current, [], gesture, mark, **asked)
    return {'gesture': gesture, 'edit': edits[-1]}


def forget(item) -> int:
    """La card disparaît : ses pistes aussi. Rend le nombre de lignes retirées."""
    from wama.common.models import SettingTrack
    deleted, _detail = SettingTrack.objects.filter(**address(item)).delete()
    _release(item)
    return deleted
