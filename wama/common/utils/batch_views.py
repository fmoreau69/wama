"""
WAMA Common — Les VUES DE LOT : fabrique commune (`make_batch_views`).

Le modèle de lot (`BatchMixin`, `register_batch_sync`), la file (`build_batches_list`,
`_queue_entry.html`) et la MANIPULATION de la file (`make_queue_manipulation_views` :
réordonner, déplacer, sortir, fusionner) étaient communs et adoptés 10/10. Les six ACTIONS de
lot, elles, restaient écrites à la main dans chaque app — même forme à chaque fois — :
`batch_start`, `batch_update`, `batch_delete`, `batch_duplicate`, `batch_download`,
`batch_status`. Mesuré le 2026-09-22 (question de Fabien : « le fonctionnement batch est
commun et porté ? ») : 60 lectures de lot recopiées sous cinq graphies, dont des lectures NON
ordonnées là où l'ordre compte. La fabrique manquante était déjà écrite, dans le générateur
d'apps (`codegen/views_gen.py`, corps conventionnels paramétrés par le manifeste) : elle est
EXTRAITE ici (`ROUTE §11 #36`), le générateur la consomme, les apps la rallient au fil des
portages (critère de grille `batch_views_common`).

Prérequis de convention — les mêmes que la fabrique de file :
  - batch.items      : related_name des membres (éléments en FK directe, ou lignes de liaison) ;
  - élément.status / progress / task_id / error_message / user ;
  - signaux `register_batch_sync` branchés (le lot VIDÉ est purgé par le signal — la vue ne
    supprime JAMAIS le lot par l'instance qu'elle tient : après le dernier `item.delete()`, elle
    n'a plus d'id ; mesuré sur converter_01 le 22/09).

Usage (views.py de l'app) :
    from wama.common.utils.batch_views import make_batch_views
    _bv = make_batch_views(work_model=Description, batch_model=BatchDescription, get_user=get_user,
                           task=describe_content,
                           output_fields=('result_file',), params_fields=(...), schema=PARAMS_JSON,
                           item_model=BatchDescriptionItem, fk_name='description')
    batch_start, batch_delete = _bv['batch_start'], _bv['batch_delete'] …

Les deux formes de rattachement du dépôt sont servies par les briques de `batch_common`
(`batch_elements` pour lire, `attach_to_batch` pour rattacher) : la fabrique ne connaît la
forme que par ses kwargs (`item_model`/`fk_name` pour la liaison ; `batch_attr`/`row_field` pour
la FK directe).
"""
import copy
import datetime
import io
import json
import zipfile
from pathlib import Path

from django.http import FileResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_GET, require_POST

from wama.common.services import (batch_identity, batch_plan, batch_settings, card_activity,
                                  card_pipelines, revisions)
from wama.common.utils.batch_common import attach_to_batch, batch_elements
from wama.common.utils.process_control import begin_processing, passes_asked
from wama.common.utils.queue_duplication import duplicate_instance, release_card_files

#: Remise à zéro d'un élément relancé / dupliqué — l'idiome des 10 apps.
DEFAULT_RESET = {'status': 'PENDING', 'progress': 0, 'task_id': '', 'error_message': ''}


def default_reset(progress_field: str = 'progress') -> dict:
    """`DEFAULT_RESET` d'un élément dont la progression porte un autre nom (anonymizer :
    `blur_progress`) — c'est cette colonne qu'une relance et une copie remettent à zéro."""
    return {(progress_field if key == 'progress' else key): value for key, value in DEFAULT_RESET.items()}


def read_settings_payload(request, schema=None, schema_names=(), list_names=(), held=None):
    """Les RÉGLAGES postés à une vue d'édition — JSON ou formulaire, coercés selon le schéma.

    `list_names` : les champs HORS schéma qui sont une liste (`replace_own`) — gardés entiers ; un
    réglage en liste se dit par son type (`multiselect`), les autres n'en gardent que la première.

    ⚠ `request.body` n'est lu QUE sur un POST JSON : sur un `FormData`, le middleware CSRF a déjà
    consommé le flux et `request.body` lève `RawPostDataException` (leçon de `ids_from_request`).
    ⚠ COERCER selon le schéma AVANT tout `setattr` (défaut vécu le 02/09) : le FormData d'une
    modale poste TOUTES ses valeurs, VIDES comprises — `''` sur une colonne Integer plante au
    save. `coerce_schema_values` type ('640'→640, 'true'→True) ; un champ du schéma laissé VIDE
    veut dire « ne pas toucher », jamais « effacer » — il est retiré… SAUF quand le TYPE du
    réglage dit que le vide est une valeur (`param_schema.emptied_values`, 2026-11-25 : un texte
    vidé est vidé, un nombre sans défaut n'est plus réglé). La liste par app (`empty_is_value`) est
    retirée : elle ne se lisait pas du schéma, et les jumelles la perdaient.
    Un réglage posté hors de la NATURE de l'élément est retiré (`settings_outside_nature`,
    2026-11-19) : la ⚙ et le volet le cachent, leur lecture le poste.
    Une valeur ILLISIBLE lève `SettingsRefused` (une `ValueError`, 400) — sauf celle que l'élément
    tient déjà (`held`, `held_settings`) : cf. `settings_from_values`.
    """
    json_body = (request.content_type or '').startswith('application/json')
    if json_body:
        try:
            data = json.loads(request.body or '{}') or {}
        except (ValueError, TypeError):
            data = {}
    else:
        data = dict(request.POST)
    # Un réglage `multiselect` du schéma est une liste lui aussi (2026-11-19) : gardé entier — le
    # JSON de son champ caché (une modale) ou la liste elle-même (l'inspecteur), que la coercition
    # assainit.
    from wama.common.utils.param_schema import _pget
    lists = set(list_names or ()) | {_pget(p, 'name') for p in schema or ()
                                     if _pget(p, 'type') == 'multiselect'}
    # Un choix qui garde PLUSIEURS valeurs (`Param.several`, 2026-12-21) : la liste de l'inspecteur ou
    # le champ répété restent entiers ; le JSON d'une liste posté en un champ se lit à la coercition.
    several = {_pget(p, 'name') for p in schema or () if _pget(p, 'several')}
    data = {k: (v if k in lists or (k in several and (len(v) > 1 or json_body))
                else (v[0] if v else '')) if isinstance(v, list) else v
            for k, v in data.items()}
    return settings_from_values(data, schema, schema_names, held)


def held_settings(items, schema) -> dict:
    """{nom: valeur} des réglages du schéma que TOUS ces éléments tiennent déjà — une card, ou les
    filles d'un lot (sa ⚙ ne montre que ce qu'elles partagent). Ce que la porte ne rejuge pas."""
    from wama.common.utils.param_schema import _pget
    from wama.common.services.revisions import OPTIONS_CONTAINER

    def value_of(item, name):
        if hasattr(item, name):
            return getattr(item, name)
        container = getattr(item, OPTIONS_CONTAINER, None)     # un réglage sans colonne (jumelle)
        return container.get(name) if isinstance(container, dict) else None

    held = {}
    for name in (_pget(p, 'name') for p in schema or ()):
        values = [value_of(item, name) for item in items] if name else []
        if values and all(v == values[0] for v in values):
            held[name] = values[0]
    return held


def settings_from_values(data: dict, schema=None, schema_names=(), held=None) -> dict:
    """La lecture des réglages une fois REÇUS — d'une requête (`read_settings_payload`) ou d'ailleurs
    (les `params` d'un nœud du Studio, `make_batch_views._write_outside_request`) : coercés selon le
    schéma, retirés s'ils sortent de la NATURE de l'élément, un champ de `schema_names` laissé vide
    retiré sauf si son TYPE fait du vide une valeur (`param_schema.emptied_values`). Une lecture :
    la seconde, écrite dans la fabrique, n'avait pas la règle de nature (revérification du
    2026-11-19).

    Une valeur que le schéma ne peut pas appliquer lève `SettingsRefused` en la nommant, et rien
    n'est écrit (2026-12-04) : elle était remplacée par le défaut — ou effacée, une date — sans le
    dire. `held` : ce que l'élément tient déjà, jamais rejugé (`param_schema.schema_refusals`)."""
    emptied = {}
    if schema:
        from wama.common.utils.param_schema import refuse_unreadable, settings_outside_nature
        # Ce qui sort de la NATURE de l'élément n'est pas un de ses réglages (2026-11-19) : la ⚙ et
        # le volet le cachent, leur lecture le poste quand même. Retiré AVANT de juger.
        outside = settings_outside_nature(schema, data)
        data = {k: v for k, v in data.items() if k not in outside}
        refuse_unreadable(schema, data, held)
        try:
            from wama.common.utils.param_schema import coerce_schema_values, emptied_values
            emptied = emptied_values(schema, data)
            data = {**data, **coerce_schema_values(schema, data), **emptied}
        except Exception:
            pass    # schéma inexploitable : les données brutes restent (comportement d'avant)
    names = set(schema_names or ()) - set(emptied)
    return {k: v for k, v in data.items() if not (v == '' and k in names)}


#: Ce qu'un geste de la mère POSTE à côté des réglages (`make_batch_views._gesture`) : jamais un
#: réglage, ni dans les filles ni dans la référence du lot. `batch_mode` : le mode du ▶ du lot
#: (`batch_plan.mode_asked`, `ROUTE §10.6` 4.5 marche 4) — il voyage avec le lancement, jamais
#: retenu comme réglage.
GESTURE_FIELDS = ('scope', 'replace_own', 'batch_mode')

#: Ce que DJANGO poste pour lui-même dans un formulaire (le jeton de `{% csrf_token %}`) : jamais un
#: réglage non plus. Mesuré le 2026-11-17 : deux références de lot sur trois le retenaient (la ⚙ de lot
#: du composer l'ajoute à son FormData, la référence gardait le posté brut).
TRANSPORT_FIELDS = ('csrfmiddlewaretoken',)


def _settings_only(data: dict) -> dict:
    return {k: v for k, v in (data or {}).items()
            if k not in GESTURE_FIELDS and k not in TRANSPORT_FIELDS}


def _within_choices(item, name, value) -> bool:
    """Vrai si le champ `name` du modèle n'a pas de liste fermée, ou si `value` en fait partie —
    chacune de ses valeurs, quand le réglage en tient PLUSIEURS (`auto_model.several_values`,
    2026-12-26 : un choix fixe dont la colonne garde une liste)."""
    try:
        field = item._meta.get_field(name)
    except Exception:
        return True
    choices = getattr(field, 'choices', None)
    if not choices:
        return True
    from wama.common.utils.auto_model import several_values
    known = {str(c[0]) for c in choices}
    return all(str(one) in known for one in several_values(value) or [value])


def _holds(item, name, value) -> bool:
    """La colonne `name` garde-t-elle `value` ? PLUSIEURS valeurs d'un réglage à valeur unique
    (`auto_model.several_values`, 2026-12-21) ne vont que dans une colonne qui garde une liste
    (JSON) ; ailleurs elles sont IGNORÉES, comme une valeur hors des choix — jamais écrites en texte."""
    from django.db.models import JSONField

    from wama.common.utils.auto_model import several_values
    if several_values(value) is None:
        return True
    try:
        field = item._meta.get_field(name)
    except Exception:
        return False
    return isinstance(field, JSONField)


def _within_length(item, name, value):
    """Un texte coupé à la longueur de la colonne du champ `name` (s'il en a une)."""
    try:
        limit = getattr(item._meta.get_field(name), 'max_length', None)
    except Exception:
        return value
    return value[:limit] if isinstance(value, str) and limit else value


def apply_item_settings(item, data, *, params_fields=(), options_field=None, extra_names=()):
    """Pose sur `item` les réglages présents dans `data` — colonnes déclarées (`params_fields`)
    et, s'il existe, le conteneur JSON `options_field` pour les champs de schéma HORS colonnes
    (`extra_names`, idiome `params_storage`). Rend la liste des champs touchés (pour
    `save(update_fields=…)`) ; rien n'est sauvé ici.

    Une valeur HORS des `choices` du champ du modèle est IGNORÉE, jamais écrite (2026-09-26,
    contrat générique `tests_item_settings_contract`) : le reader le faisait à la main champ par
    champ, les autres apps l'écrivaient — ou plantaient en 500 quand elle dépassait la colonne.
    Un TEXTE plus long que sa colonne est COUPÉ à sa longueur (2026-10-21 — l'avant-propos de la
    page de correction du transcriber le faisait à la main, `title[:300]`)."""
    touched = []
    for name in params_fields:
        if name in data:
            if not _within_choices(item, name, data[name]) or not _holds(item, name, data[name]):
                continue
            setattr(item, name, _within_length(item, name, data[name]))
            touched.append(name)
    if options_field:
        extras = {k: data[k] for k in extra_names if k in data}
        if extras:
            current = dict(getattr(item, options_field, None) or {})
            current.update(extras)
            setattr(item, options_field, current)
            touched.append(options_field)
    return touched


def _column_value(item, field):
    value = field.value_from_object(item)
    if hasattr(value, 'name') and hasattr(value, 'storage'):      # FieldFile : son chemin
        return value.name
    return copy.deepcopy(value)       # un JSON modifié EN PLACE doit se voir comme changé


def columns_snapshot(item) -> dict:
    """Les colonnes de `item` telles qu'elles sont À CET INSTANT — à prendre juste après l'avoir
    lu, avant d'y poser des réglages (`columns_changed`)."""
    return {f.attname: _column_value(item, f) for f in item._meta.concrete_fields
            if not f.primary_key}


def columns_changed(item, before: dict) -> list:
    """Les colonnes que l'écriture des réglages a CHANGÉES depuis `columns_snapshot` — ce que
    sauve une vue de réglages, et rien d'autre (2026-10-22). Les réglages s'enregistrent désormais
    PENDANT un traitement (décision de Fabien) : un `save()` complet réécrirait le statut, la
    progression et les sorties que la tâche vient d'écrire en base avec les valeurs lues avant
    elle — une card finie qui repasse « en cours », une sortie effacée."""
    by_attname = {f.attname: f for f in item._meta.concrete_fields if not f.primary_key}
    return [by_attname[name].name for name, old in before.items()
            if name in by_attname and _column_value(item, by_attname[name]) != old]


#: Comment s'écrivent les entrées du ZIP d'un modèle d'élément — DÉCLARÉ une fois, par sa
#: fabrique de lot (`make_batch_views` : `output_name`, `output_field`, `output_text`,
#: `item_label`), et lu par les DEUX ZIP : celui d'un lot (`batch_download`) et celui de la file
#: (`progress_views.make_progress_views` → `download_all`, 2026-10-17). Avant, onze vues
#: `download_all` écrites dans les dix apps recopiaient chacune ce savoir — nom d'archive, nom des
#: entrées, formats rendus — et deux s'y trompaient (l'imager oubliait ses vidéos).
_ZIP_DECLARATIONS = {}

#: L'ÉCRIVAIN DES RÉGLAGES d'un élément, par modèle d'élément — la fonction que la ⚙ de lot et la
#: route d'élément de l'app partagent (`apply_settings`, sinon le chemin déclaratif
#: `apply_item_settings`, plus `after_update`), inscrit par la fabrique de lot de l'APP comme le
#: nommage des ZIP. Lu hors requête par `write_element_settings` : le Studio y écrit les réglages
#: d'une ÉTAPE de card avant de la lancer (ROUTE §10.6 3.3bis, D2 — 2026-10-18), là où il les
#: posait par `setattr`, sans les règles propres à l'app (facteur de l'enhancer, mode dérivé de
#: l'avatarizer).
_SETTINGS_WRITERS = {}

#: Ce qu'un ÉLÉMENT de la file déclare à sa fabrique de lot, et que ses propres gestes relisent
#: (`item_views.make_item_views` : ⧉, 🗑, ⬇, ⚙ d'une card — 2026-11-01) : la remise à zéro et les
#: sorties vidées de sa copie, sa forme de rattachement au lot, son nettoyage au retrait, son
#: schéma et son écrivain de réglages, le nommage de son résultat. Les dix apps le déclaraient
#: déjà ici pour leurs lots, et le redisaient à la main dans leurs vues d'élément.
_ELEMENT_DECLARATIONS = {}


def element_declaration(work_model):
    """La déclaration d'élément de `work_model` (`_ELEMENT_DECLARATIONS`), ou None. Inscrite au
    chargement des vues de son app : un processus qui ne les a pas chargées les importe ici."""
    found = _ELEMENT_DECLARATIONS.get(work_model)
    if found is None:
        import importlib
        try:
            importlib.import_module(f'{work_model._meta.app_config.name}.views')
        except Exception:
            return None
        found = _ELEMENT_DECLARATIONS.get(work_model)
    return found


def discard_entry(entry, work_model, *, on_delete=None) -> None:
    """Retirer une ENTRÉE de file — un lot et ses éléments, ou un élément seul : chaque élément par
    LE geste de retrait (`item_views.discard_element` : sa tâche, le nettoyage de l'app, sa
    progression, ses fichiers libérés, la ligne), puis le lot s'il n'avait aucun élément (un lot vidé
    part par le signal). `on_delete` : le nettoyage de l'app, sinon celui qu'elle DÉCLARE
    (`element_declaration`). Le corps de la 🗑 d'un lot (`batch_delete`), sorti le 2026-12-23 pour
    le retrait pour tous (`share_removal`), qui retire hors d'une requête."""
    from wama.common.utils.batch_common import batch_elements, batch_model_for
    from wama.common.utils.item_views import declaration_for, discard_element
    declared = declaration_for(work_model)
    if on_delete is None:
        on_delete = (element_declaration(work_model) or {}).get('on_delete')
    progress_key = ((getattr(declared, 'progress_key', '') or f'{declared.app_id}_progress_{{pk}}')
                    if declared is not None else '')
    if type(entry) is not batch_model_for(work_model):
        discard_element(entry, progress_key=progress_key, on_delete=on_delete)
        return
    for item in batch_elements(entry, work_model):
        discard_element(item, progress_key=progress_key, on_delete=on_delete)
    lot_model = type(entry)
    if lot_model._default_manager.filter(pk=entry.pk).exists() and not batch_elements(
            lot_model._default_manager.get(pk=entry.pk), work_model):
        lot_model._default_manager.filter(pk=entry.pk).delete()


def settings_saved(item, touched, *, before=None, user=None, place: str = 'settings') -> None:
    """Une fois les réglages d'un élément ENREGISTRÉS — par ses trois écrivains (la ⚙ de sa card,
    celle de son lot, une étape du Studio) : ce qu'un réglage entraîne HORS de l'élément, que la
    fonction de réglage ne peut pas faire (elle sert aussi à vérifier, sans rien écrire). Le
    fichier d'un contenu texte suit son cache (`port_fields.follow_typed_content`, 2026-11-29).

    C'est une SAISIE (`typed=True`, 2026-12-02 : un texte corrigé dans un réglage prend le chemin
    d'un texte tapé à la card ou d'un fichier versé, il devient le fichier du port) à DEUX
    conditions, lues et non supposées : le schéma de l'app DÉCLARE ce cache parmi ses réglages (les
    paroles du composer, le texte à dire de l'avatarizer — pas le texte du synthesizer, que sa ⚙ ne
    propose pas et qui n'est qu'une forme nettoyée de son document), et l'écriture dit l'avoir
    CHANGÉ. `touched=None` (« tous les champs », sans dire lesquels ont changé) n'est jamais une
    saisie : le fichier présent se garde, la règle d'un process (relevé par le relecteur au
    contexte neuf — la ⚙ d'un lot aurait remplacé un document versé par son texte nettoyé).
    Avec `before` (les colonnes d'avant, `columns_snapshot`), ce qui a changé est un GESTE de l'historique de la
    card : qui, quand, où, de quelle valeur à quelle autre (`setting_changes.record`, 2026-12-27). Une version
    reprise ne le passe pas : elle n'entre jamais dans l'historique.
    Ne lève jamais : les réglages sont enregistrés, un écart se journalise."""
    if before is not None:
        from wama.common.services import setting_changes
        setting_changes.record(item, before, user=user, place=place)
    from wama.common.utils import port_fields
    follow = getattr(port_fields, 'follow_typed_content', None)   # un service lancé avant elle
    try:
        changed = None if touched is None else list(touched)
        if follow is not None:
            follow(item, changed, typed=changed is not None and _content_is_a_setting(item))
    except Exception:
        import logging
        logging.getLogger(__name__).warning('[réglages] contenu texte de %s non suivi', item,
                                            exc_info=True)
    # Un réglage revenu à sa valeur du lancement : l'étape qu'il avait périmée ne l'est plus (2026-12-27).
    from wama.common.services.process_pipeline import settle_card
    settle_card(item)
    from wama.common.services import fork_follow
    fork_follow.changed(item)
    if before is not None:
        from wama.common.utils import derived_cards
        follow = getattr(derived_cards, 'settings_follow', None)   # un service lancé avant elle
        if follow is not None:
            follow(item, before, user=user)


def lay_settings(item, values: dict, *, user=None, place: str = 'settings') -> None:
    """Pose sur `item` des réglages TELS QU'UNE AUTRE CARD LES TIENT (`{colonne ou option: valeur}` : l'originale
    d'une version, la source d'une variation) et les enregistre, avec la fin de tout écrivain de réglages
    (`settings_saved`). Aucune règle d'app à rejouer : l'autre card les a déjà passées."""
    from wama.common.services.revisions import OPTIONS_CONTAINER
    fields = {f.attname: f for f in item._meta.concrete_fields}
    before, names, options = columns_snapshot(item), [], {}
    for name, value in values.items():
        if name in fields:
            setattr(item, name, fields[name].to_python(value))
            names.append(fields[name].name)
        else:
            options[name] = value
    if options:
        setattr(item, OPTIONS_CONTAINER, {**(getattr(item, OPTIONS_CONTAINER, None) or {}), **options})
        names.append(OPTIONS_CONTAINER)
    item.save(update_fields=names)
    settings_saved(item, names, before=before, user=user, place=place)


def _content_is_a_setting(item) -> bool:
    """Le schéma de réglages de l'app DÉCLARE-t-il le cache du contenu texte de cet élément ? Seule
    une app qui propose ce texte dans sa ⚙ le fait TAPER là (`settings_saved`)."""
    from wama.common.utils.port_fields import typed_content_cache
    cache = typed_content_cache(item)
    if not cache:
        return False
    schema = (element_declaration(type(item)) or {}).get('schema')
    schema = schema(item) if callable(schema) else schema
    return cache in {p.get('name') for p in (schema or []) if isinstance(p, dict)}


def write_element_settings(item, data, *, user=None, place: str = 'settings') -> list:
    """Pose `data` sur l'élément `item` par l'écrivain de réglages DÉCLARÉ de son app — celui de sa
    ⚙ — puis le sauve. Les valeurs sont coercées par le schéma (une chaîne de formulaire comme une
    valeur typée) ; un champ du schéma laissé VIDE veut dire « ne pas toucher ». Rend les champs
    écrits — ceux que l'écrivain a CHANGÉS quand il ne les nomme pas (`columns_changed`). Lève `ValueError`
    sur un refus de l'app (rien n'est sauvé), `LookupError` si aucune fabrique n'a inscrit
    d'écrivain pour ce modèle. `user`, `place` : qui, et d'où — ce que l'historique en garde."""
    writer = _SETTINGS_WRITERS.get(type(item))
    if writer is None:
        raise LookupError(f"aucun écrivain de réglages déclaré pour {type(item).__name__}")
    before = columns_snapshot(item)
    touched = writer(item, dict(data or {}))
    if touched is None:
        touched = columns_changed(item, before)
    if touched:
        item.save(update_fields=list(touched))
        settings_saved(item, touched, before=before, user=user, place=place)
    return touched


def _surface_of(work_model):
    """La surface du registre de détail qui DÉCLARE ce modèle — son accesseur (`surface_of`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    return DetailRegistry.surface_of(work_model)


def _passes_within_kept_versions(owner, passes: int) -> None:
    """Un lot répété qui garde chaque passage comme version ne lance pas plus de passages que la limite
    « versions gardées » de son propriétaire n'en laisse (`ROUTE §10.6` 4.5, marche 5) : au-delà, les
    premiers passages perdraient leur contenu avant la fin. Lève `ValueError`, en disant les issues."""
    from wama.accounts.limits import KEPT_VERSIONS, raise_hint
    limit = revisions.kept_versions_limit(owner)
    if limit and passes > limit:
        raise ValueError(
            f"La limite de versions gardées est de {limit} : {passes} passages gardés comme versions "
            f"effaceraient le contenu des premiers. Lancez au plus {limit} passages, ou décochez "
            f"« Garder chaque passage comme version »{raise_hint(owner, KEPT_VERSIONS)}.")


#: Les champs qui NOMMENT un élément, dans l'ordre où on les lit.
LABEL_FIELDS = ('input_filename', 'filename', 'name', 'title')


def element_label(item, item_label=None) -> str:
    """Le nom LISIBLE d'un élément : celui que l'app déclare (`item_label`), sinon le premier de ses
    champs de nom — une règle, lue par la fabrique (`batch_status`) et par l'écrivain de ZIP."""
    if item_label is not None:
        return item_label(item)
    for name in LABEL_FIELDS:
        value = getattr(item, name, None)
        if value:
            return str(value)
    return ''


def own_name(item) -> str:
    """Le nom que l'utilisateur a DONNÉ à l'élément par un de ses réglages (une colonne de
    `LABEL_FIELDS`), '' sinon — jamais le nom que le modèle calcule pour l'afficher (`filename`, une
    propriété : « Character 12 »). Lu par la glu qui nomme un fichier d'après lui (2026-12-26)."""
    columns = {f.name for f in item._meta.concrete_fields}
    return next((str(getattr(item, n)) for n in LABEL_FIELDS if n in columns and getattr(item, n)), '')


def _render_safely(render, item, fmt):
    try:
        return render(item, fmt)
    except Exception:
        return None


def zip_elements(work_model, items, request, declaration=None):
    """Le ZIP des RÉSULTATS de `items` (seuls les éléments réussis y entrent) : `(tampon, format)`.
    La règle d'écriture est celle de `ResultArchive.add_elements`."""
    archive = ResultArchive()
    fmt = archive.add_elements(work_model, items, request, declaration)
    return archive.zip(), fmt


class ResultArchive:
    """Les entrées d'un ZIP de RÉSULTATS, nommées sans collision — l'écrivain que partagent le ZIP
    d'un lot, celui de la file (`zip_elements`) et celui d'une exécution du Studio
    (`studio/services/run_results.py`, 2026-10-20), qui y range les éléments de PLUSIEURS apps à
    côté de fichiers. Rien n'est écrit avant `zip()` : un appelant qui n'a qu'une entrée peut la
    servir telle quelle (`entries`)."""

    def __init__(self):
        self.entries = []          # [(nom, Path | octets)]
        self._used = set()

    def _unique(self, name):
        import os
        stem, ext = os.path.splitext(name)
        n, candidate = 1, name
        while candidate in self._used:
            n += 1
            candidate = f'{stem}_{n}{ext}'
        self._used.add(candidate)
        return candidate

    def add_bytes(self, name, data):
        self.entries.append((self._unique(name), data))

    def add_file(self, path, name=''):
        self.entries.append((self._unique(name or Path(path).name), Path(path)))

    @staticmethod
    def named(name, suffix):
        """Un nom IMPOSÉ à une entrée (le `-o` d'une ligne de lot du Studio), complété de
        l'extension de son fichier s'il n'en porte pas — `''` sans nom."""
        import os
        if not name:
            return ''
        return name if os.path.splitext(name)[1] else f'{name}{suffix}'

    def zip(self):
        buf = io.BytesIO()
        # ZIP_DEFLATED : l'idiome des `batch_download` d'app (anonymizer, synthesizer, converter).
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for name, data in self.entries:
                if isinstance(data, Path):
                    z.write(data, name)
                else:
                    z.writestr(name, data)
        buf.seek(0)
        return buf

    def add_elements(self, work_model, items, request, declaration=None, name=''):
        """Ajoute les RÉSULTATS de `items` (seuls les éléments réussis) ; rend le format demandé.

        Une règle, dans cet ordre :
          1. app LATE-BINDING (`export_binding='late'` : describer, reader, transcriber) — chaque
             entrée est RENDUE au format demandé (`?format=`, borné aux formats déclarés), par le rendu
             que l'app a enregistré ; un rendu qui échoue retombe sur le premier format déclaré (l'idiome
             des trois vues de file, « jamais un ZIP en erreur pour un élément ») ;
          2. résultat TEXTE déclaré (`output_text`, apps générées) — une entrée `.txt` ;
          3. sinon les sorties DÉCLARÉES de la card (`send_to.sorties_de` : `result_file` et
             `result_files` de sa spec de détail — la même lecture qu'« Envoyer vers… ») ; repli sur le
             champ servi (`output_field`) pour un modèle sans spec. ⚠ Lire un NOM de champ au lieu de
             la déclaration faisait répondre 404 au ZIP de lot de l'imager et du composer
             (`output_file` par défaut, champ qu'ils n'ont pas — mesuré le 2026-10-17).
        Une entrée prend le nom DÉCLARÉ (`output_name`, quand l'élément n'a qu'un fichier) ou celui de
        son fichier ; deux entrées de même nom ne s'écrasent pas.

        `declaration` : celle de la fabrique appelante (le ZIP de lot passe la sienne) ; absente, celle
        que l'app a inscrite pour ce modèle (`_ZIP_DECLARATIONS`, lue par le ZIP de file).
        `name` : un nom IMPOSÉ, qui prime sur le nom déclaré — le `-o` d'une ligne de lot du Studio
        (2026-10-21) ; sa souche pour une entrée rendue, l'extension du fichier s'il n'en porte pas.
        """
        import os

        from wama.common.utils.export_formats import (export_builder_for, is_late_binding,
                                                      requested_format)
        app = work_model._meta.app_label
        decl = declaration if declaration is not None else (_ZIP_DECLARATIONS.get(work_model) or {})
        output_name, output_field = decl.get('output_name'), decl.get('output_field')
        output_text = decl.get('output_text')
        render = export_builder_for(app) if is_late_binding(app) else None
        fmt = requested_format(app, request.GET) if render is not None else ''
        first = requested_format(app, {}) if render is not None else ''
        surface = _surface_of(work_model) if render is None and not output_text else None

        for item in items:
            if getattr(item, 'status', '') != 'SUCCESS':
                continue
            if render is not None:
                built = _render_safely(render, item, fmt) or (
                    fmt != first and _render_safely(render, item, first))
                if built:
                    ext, data = built
                    stem = os.path.splitext(name)[0] if name else export_stem(work_model, item, decl)
                    self.add_bytes(f'{stem}.{ext}', data)
                continue
            if output_text:
                text = getattr(item, output_text, '') or ''
                if text:
                    from wama.common.utils.output_naming import compose_output_name
                    src = getattr(item, 'input_file', None)
                    entry = self.named(name, '.txt') or \
                        (output_name(item) if output_name is not None else '') or \
                        compose_output_name(app=app, ext='.txt', item_id=item.pk,
                                            source_name=Path(src.name).name if src else '')
                    self.add_bytes(entry, text)
                continue
            paths = []
            if surface:
                from wama.common.services.send_to import result_paths
                paths = result_paths(surface, item)
            if paths:
                single = len(paths) == 1
                declared = (self.named(name, paths[0].suffix) if single else '') or \
                    (output_name(item) if output_name is not None and single else '') or ''
                for path in paths:
                    self.add_file(path, declared or path.name)
                continue
            out = getattr(item, output_field, None) if output_field else None
            if out:
                entry = self.named(name, Path(out.name).suffix) or \
                    (output_name(item) if output_name is not None else '') or Path(out.name).name
                # Le fichier par son CHEMIN quand il en a un : une vidéo n'est pas lue en mémoire
                # (le ⬇ d'une card sert l'entrée telle quelle, `item_views`).
                try:
                    local = Path(out.path)
                except (NotImplementedError, ValueError):
                    local = Path()
                if local.name and local.is_file():
                    self.add_file(local, entry)
                else:
                    self.add_bytes(entry, out.read())
        return fmt

    def add_contents(self, work_model, items, request, content, declaration=None, folder_of=None):
        """Ajoute ce que le menu ⬇ d'un lot a CHOISI (`export_formats.lot_menu`, 2026-11-27,
        demande de Fabien : « laisser le choix à l'utilisateur de ce qu'il veut dans le zip ») :

          * `inputs`          — ce que chaque card a REÇU, quel que soit son état : le fichier de
                                CHACUN de ses ports (`port_fields.card_inputs` — les paroles, la
                                partition, une voix de référence, un contexte… ; l'entrée
                                déclarée, `batch_identity.entry_file`, porte son vrai nom), et sa
                                consigne rendue en `.txt` (elle reste en base : aucun fichier
                                stocké, `INPUT_MODEL_MATCHING §6.13`) ;
          * `output:<champ>`  — ce fichier d'étape de chaque card (`export_formats.step_outputs`,
                                ce que le ⬇ d'une card offre par `?output=`) ;
          * `all`             — par card, un DOSSIER à son nom (`folder_of`) : son entrée, ses
                                résultats (la règle d'`add_elements`) et ses fichiers d'étapes,
                                chaque fichier une fois.
        Rend le format des résultats rendus (`all`), sinon ''."""
        from wama.common.services.batch_identity import element_entries, entry_file
        from wama.common.utils.export_formats import step_output_file, step_outputs
        from wama.common.utils.output_naming import user_file_name

        # L'entrée porte son VRAI nom, celui que la card et le titre du lot disent (la provenance,
        # `batch_identity.element_entries`) — la copie de travail peut porter un suffixe
        # (2026-12-01) —, rendu sûr pour une archive (`output_naming.user_file_name` : un titre
        # importé par URL porte des « / » et des caractères que Windows refuse). Le nom garde
        # l'extension du fichier SERVI ; celle du nom d'origine s'ôte quand c'est la même, ou quand
        # WAMA la connaît (`media_extensions`, la règle du nom de dossier ci-dessous) — « Sonate
        # Op. 27 » garde son point.
        import os
        from wama.common.app_registry import media_extensions
        items = list(items)
        known = {ext for exts in media_extensions().values() for ext in exts}
        told_names =({item.pk: entry.get('name') or '' for item, entry
                       in zip(items, element_entries(items))} if content in ('inputs', 'all') else {})

        def without_known_extension(named, served=''):
            stem, ext = os.path.splitext(named)
            return stem if ext and (ext[1:].lower() in known or ext.lower() == served.lower()) else named

        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import card_inputs, input_rows

        reader = getattr(getattr(request, 'user', None), 'pk', None)

        def received_name(item, name, path):
            """Le nom d'un fichier d'un AUTRE port : celui sous lequel il a été reçu (la table
            commune des entrées le garde, `original_name`), sinon celui du disque."""
            if item.pk not in received_names:
                received_names[item.pk] = {
                    row.file.name: row.original_name for row in input_rows(item)
                    if row.file and getattr(row, 'original_name', '')}
            told = received_names[item.pk].get(name)
            if not told:
                return path.name
            return user_file_name(without_known_extension(told, path.suffix)) + path.suffix

        received_names = {}

        def received(item):
            """Les autres ports de la card (voix de référence, contexte, consigne…) : à SON
            propriétaire seulement. Un compte qui la reçoit en partage garde ce qu'il recevait —
            l'entrée déclarée —, tant que rien ne décide de lui servir le reste."""
            return card_inputs(item) if getattr(item, 'user_id', None) == reader else []

        def declared_name(path, item, name=''):
            """Le nom de l'entrée DÉCLARÉE : le vrai, celui que la card dit — sa provenance, sinon
            le nom sous lequel la table commune des entrées l'a reçue."""
            told = told_names.get(item.pk)
            if not told:
                return received_name(item, name, path) if name else path.name
            if not path.suffix:                     # rien à comparer : le nom tel qu'il est dit
                return user_file_name(told)
            return user_file_name(without_known_extension(told, path.suffix)) + path.suffix

        from wama.common.services.light_inputs import read_path, unreadable

        def input_names(item):
            main = entry_file(item)
            return main, ([main] if main else []) + [value.name for _port, value in received(item)
                                                     if not isinstance(value, str) and value.name != main]

        def input_paths(item):
            """Les entrées de la card : `[(chemin ABSOLU d'un fichier présent, nom)]` — l'entrée
            déclarée d'abord, sous son vrai nom, puis le fichier de chacun de ses autres ports."""
            main, names = input_names(item)
            found = []
            for name in names:
                path = Path(read_path(name))        # celle d'une card déposée, dans son dossier connecté
                if path.is_file():
                    found.append((path, declared_name(path, item, name) if name == main
                                  else received_name(item, name, path)))
            return found

        def add_input(item, path, told):
            """Une entrée de la card telle qu'elle l'ENTEND : sous une coupe (une card extraite pointe le
            fichier source entier et y pose ses marquages, `media_cut.card_kept`), la seule partie utile,
            découpée à la demande par le Converter (`inline_convert.cut_to`, Fabien 2026-12-21) — jamais
            rangée : le fichier source reste le seul fichier. Une coupe qui ne se découpe pas rend le
            fichier entier, et le journal le dit."""
            import logging
            import tempfile

            from wama.common.utils.media_cut import card_kept
            from wama.common.utils.port_fields import canonical_port
            from wama.converter.utils.inline_convert import cut_to
            try:
                port = next((port for port, value in card_inputs(item) if not isinstance(value, str)
                             and Path(read_path(value.name)).resolve() == path.resolve()), '')
                kept = (card_kept(item, canonical_port(item, port)) or {}).get('kept') if port else None
                if kept:
                    with tempfile.TemporaryDirectory(prefix='wama_cut_') as folder:
                        with open(cut_to(str(path), kept, os.path.join(folder, path.name)), 'rb') as cut:
                            self.add_bytes(told, cut.read())
                    return
            except Exception:
                logging.getLogger(__name__).warning(
                    "[archive] %s : coupe non découpée, fichier entier rendu", path.name, exc_info=True)
            self.add_file(path, told)

        def instructions(item):
            """Les CONSIGNES de la card, rendues en texte : `[(nom, texte)]` — le libellé du port. Et, à la
            place d'une entrée restée dans un dossier connecté qui ne la rend plus, la phrase qui le dit."""
            return [(f"{(INPUT_TYPES.get(port) or {}).get('label') or port}.txt", value)
                    for port, value in received(item) if isinstance(value, str)] + [
                (f'{os.path.basename(name)} - absent.txt', said)
                for name in input_names(item)[1] if (said := unreadable(name))]

        if content == 'inputs':
            several = len(items) > 1
            for item in items:
                for path, told in input_paths(item):
                    add_input(item, path, told)
                for name, text in instructions(item):
                    owner = (folder_of(item) if folder_of else '') or element_label(item)
                    self.add_bytes(f'{user_file_name(owner)} - {name}' if several and owner
                                   else name, text)
            return ''
        if content.startswith('output:'):
            field = content.split(':', 1)[1]
            for item in items:
                for found in step_outputs(item):
                    if found['field'] != field:
                        continue
                    # `?format=` : une partition rendue ; celle qu'on ne sait pas rendre reste ce
                    # qu'elle est — l'archive d'un lot ne perd jamais un élément.
                    name, data = (step_output_file(found, request.GET.get('format') or '',
                                                   title=(folder_of(item) if folder_of else '')
                                                   or element_label(item))
                                  or step_output_file(found))
                    self.add_bytes(name, data) if isinstance(data, bytes) else self.add_file(data, name)
            return ''
        if content != 'all':
            raise ValueError(content)
        fmt = ''
        for rank, item in enumerate(items, 1):
            # Le nom de la card, sans l'extension que porte un nom de fichier de sortie — une
            # extension que WAMA CONNAÎT (`media_extensions`) : « Sonate Op. 27 » garde son point.
            named = without_known_extension((folder_of(item) if folder_of else '') or element_label(item))
            folder = named.replace('/', '-').strip() or f'{rank:02d}'
            start, taken = len(self.entries), set()
            for path, told in input_paths(item):
                add_input(item, path, told)
                taken.add(path.resolve())
            for name, text in instructions(item):
                self.add_bytes(name, text)
            fmt = self.add_elements(work_model, [item], request, declaration) or fmt
            taken |= {Path(d).resolve() for _n, d in self.entries[start:] if isinstance(d, Path)}
            for found in step_outputs(item):
                if Path(found['path']).resolve() not in taken:
                    self.add_file(found['path'], found['name'])
            # Le dossier de la card : ses entrées gardent leur nom À ELLE (deux cards peuvent avoir
            # un fichier de même nom — le nom n'est unique que dans son dossier).
            mine = self.entries[start:]
            self._used.difference_update(name for name, _d in mine)
            del self.entries[start:]
            folder = self._unique(folder)
            self.entries.extend((f'{folder}/{name}', data) for name, data in mine)
        return fmt


def export_stem(work_model, item, declaration=None):
    """Souche d'une entrée RENDUE : celle que l'app déclare (`output_name`), sinon la règle
    commune de nommage sur le nom lisible de l'élément (`item_label`, sinon ses champs de nom)."""
    import os
    from wama.common.utils.output_naming import compose_output_name
    decl = declaration if declaration is not None else (_ZIP_DECLARATIONS.get(work_model) or {})
    if decl.get('output_name') is not None:
        stem = decl['output_name'](item)
        if stem:
            return stem
    label = element_label(item, decl.get('item_label'))
    return os.path.splitext(compose_output_name(
        app=work_model._meta.app_label, item_id=item.pk, source_name=label or f'item_{item.pk}'))[0]



def lot_overview(statuses, total=None) -> tuple:
    """`(comptes, état global)` d'un LOT d'après l'état de ses éléments — la règle de
    `batch_status` (forme MESURÉE sur cinq apps) : SUCCESS si tout a réussi ; RUNNING si un
    élément est EN VOL ; FAILURE si plus rien n'attend et qu'un a échoué ; PENDING sinon. `comptes`
    en minuscules {success, running, pending, failure, …}, chaque état compté sous son nom.

    EN VOL = l'ensemble des états ouverts (`process_runs.OPEN_STATES`, celui que lit la card mère
    dans la page) : une card qui attend une ressource, ou son cycle dans un lot joué « modèle après
    modèle », n'a pas fini (marche 6 de l'ordonnanceur de lot, 2026-12-24 — un lot dont toutes les
    cards ouvertes attendaient se disait « à faire », ou « en échec » dès qu'une autre avait échoué).

    Extraite de la vue le 2026-10-20 : le run de LOT du Studio (un élément = un run enfant)
    se résume par la même règle, au lieu d'en écrire une seconde."""
    from wama.common.services.process_runs import OPEN_STATES
    counts = {'success': 0, 'running': 0, 'pending': 0, 'failure': 0}
    for status in statuses:
        key = (status or '').lower()
        counts[key] = counts.get(key, 0) + 1
    total = total or len(statuses)
    in_flight = sum(counts.get(state.lower(), 0) for state in OPEN_STATES)
    if total and counts['success'] == total:
        overall = 'SUCCESS'
    elif in_flight:
        overall = 'RUNNING'
    elif counts['failure'] and not counts['pending']:
        overall = 'FAILURE'
    else:
        overall = 'PENDING'
    return counts, overall


def make_batch_views(*, work_model, batch_model, get_user, task=None,
                     file_fields=(), output_fields=(), output_field='output_file',
                     params_fields=(), schema=None, options_field=None, extra_names=(),
                     item_model=None, fk_name=None, batch_attr='batch',
                     row_field='batch_row_index', items_related='items',
                     batch_extra=None, reset_on_start=None, reset_on_duplicate=None,
                     zip_name=None, progress_field='progress', progress_of=None,
                     item_label=None, on_delete=None,
                     task_for=None, start_only_pending=False,
                     after_update=None, item_extra=None, read_lookup=None,
                     output_name=None, start_reset_for=None, startable=None, output_text=None,
                     apply_settings=None, promote_payload=None):
    """Retourne les huit vues de lot : {'batch_start', 'batch_update', 'batch_delete',
    'batch_duplicate', 'batch_download', 'batch_status', 'batch_promote', 'batch_realign'}
    (vues Django, `pk` = id du lot).

    PROMOTION FILLE ↔ MÈRE (`MODES_QUEUE_UX §5ter`, `ROUTE §10.6` 5.3 — 2026-10-03) : la mère
    RETIENT les réglages qu'elle pose (`batch_update`) comme référence du lot
    (`common/services/batch_settings.py`, une ligne par lot) ; `batch_promote` (POST `source=<id
    d'une fille>`) fait de SES réglages la référence et les pose sur ses sœurs ; `batch_realign`
    repose la référence sur toutes les filles (400, en le disant, si le lot n'en a pas encore).
    Les trois posent par la MÊME fonction que la ⚙ de lot (`apply_settings` / chemin déclaratif),
    en deux temps, un refus n'écrivant rien. La référence suit la duplication du lot et part avec
    sa suppression.

    Args:
        task            : tâche Celery de l'élément (`.delay(id)`) — sans elle, `batch_start` répond 400.
        file_fields     : PLUS LU depuis le 2026-10-01 — `batch_delete` libère ce que l'élément
                          PORTE, lu de ses déclarations (`release_card_files` : ses `FileField`
                          et ses listes de chemins déclarées), comme l'aperçu de la confirmation.
                          Gardé à la signature pour les appelants et les jumelles pas encore
                          régénérées (`REMOVAL_LEDGER`) ; ne plus le passer.
        output_fields   : champs fichier de SORTIE — vidés à la duplication.
        output_field    : champ servi par `batch_download` (absent du modèle → 404 JSON).
        params_fields / schema / options_field / extra_names : cf. `apply_item_settings`.
                          `schema` peut être un callable(élément)->schéma quand il dépend de
                          l'élément (imager : image ou vidéo) ; les réglages postés sont alors
                          lus par élément.
        apply_settings  : callable(élément, réglages)->champs touchés | None — LA fonction de
                          l'app qui pose des réglages sur UN élément, celle que sa route
                          d'élément (`update_settings`) appelle aussi : le lot et l'élément ne
                          peuvent donc plus diverger (2026-10-02 — dans cinq apps le lot
                          réécrivait ces règles à côté, sans la validation de la route
                          d'élément ; une sixième tenait deux listes de champs, divergentes).
                          Elle ne sauve pas ; `None` = tout l'élément est sauvé.
                          Une `ValueError` = réglage REFUSÉ : la vue répond 400 avec son
                          message et n'écrit AUCUN élément du lot. Absente : le chemin
                          déclaratif (`apply_item_settings` sur `params_fields`).
        item_model, fk_name          : forme à LIAISON (`BatchXItem`, FK vers l'élément).
        batch_attr, row_field        : forme à FK DIRECTE (l'élément porte le lot et sa ligne).
        items_related   : related_name des membres sur le lot (défaut `items`).
        batch_extra     : dict|callable(lot source)->dict — champs du lot créé à la duplication
                          (converter : `media_type`, imager : `domain`).
        reset_on_start  : dict OU callable(élément) appliqué SOUS le verrou de `begin_processing`
                          (describer : `_reset_for_relaunch`) ; défaut `DEFAULT_RESET` sans
                          `status`/`task_id` — `begin_processing` pose RUNNING lui-même.
        reset_on_duplicate : dict de remise à zéro de la copie (défaut `DEFAULT_RESET`).
        progress_field  : colonne de progression ENREGISTRÉE (défaut `progress` ; anonymizer :
                          `blur_progress`) — celle que les remises à zéro par défaut visent et que
                          `batch_status` lit sans `progress_of`. Même nom que chez
                          `progress_views.make_progress_views`, qui reçoit la même déclaration
                          (2026-11-09 : la jumelle de l'anonymizer recopiait ses clés à la main).
        progress_of     : callable(élément)->int — d'où lire la progression pour `batch_status`
                          (describer/transcriber : le cache `<app>_progress_<id>`) ; défaut `progress_field`.
        item_label      : callable(élément)->str — le `filename` de chaque ligne de `batch_status`
                          (idiome mesuré : describer/transcriber) ; défaut `input_filename`/`filename`.
        on_delete       : callable(élément) appelé AVANT `item.delete()` dans `batch_delete`
                          (describer : purge du cache de progression). La révocation de la tâche
                          Celery est faite par la fabrique (`terminate=False`, idiome mesuré).
        task_for        : callable(élément)->tâche, quand la tâche dépend de l'élément
                          (transcriber : avec ou sans pré-traitement selon `preprocess_audio`) ;
                          prime sur `task`.
        start_only_pending : False (défaut, idiome MESURÉ de describer/reader/transcriber/
                          avatarizer) = ▶ de lot RELANCE tout ce qui ne tourne pas, échecs et
                          succès compris (`begin_processing` refuse seul un RUNNING) ; True =
                          ne lance que les PENDING (composer : « créer ≠ démarrer »).
        after_update    : callable(élément)->liste de champs DÉRIVÉS touchés, appelé après
                          `apply_item_settings` (avatarizer : `quality_mode` déduit de
                          `use_enhancer`) — les champs rendus s'ajoutent au `save(update_fields)`.
        item_extra      : callable(copie, original)->dict — champs de la LIGNE DE LIAISON créée à
                          la duplication (composer : `output_filename` recopié de la ligne d'origine).
        read_lookup     : callable(user, pk)->lot pour les vues de LECTURE (`batch_download`,
                          `batch_status`) — avatarizer : `visible_or_404` (un lot PARTAGÉ se lit,
                          ne s'édite pas). Défaut (2026-10-03) : `visible_or_404` aussi quand le
                          lot est partageable — jusque-là « le lot de l'utilisateur », si bien que
                          le statut et le ZIP d'un lot REÇU répondaient 404 dans 8 apps sur 10.
        output_name     : callable(élément)->str — nom de chaque entrée du ZIP de lot (enhancer :
                          `get_output_filename()`) ; défaut = le nom du fichier de sortie. Pour
                          une app LATE-BINDING (ci-dessous) : la SOUCHE de l'entrée, l'extension
                          venant du rendu (transcriber : `_output_stem`).
        start_reset_for : callable(request)->callable(élément) — quand ▶ de lot PORTE DES RÉGLAGES
                          (enhancer audio : moteur, mode, force… postés avec le démarrage), la
                          remise à zéro se fabrique depuis la requête ; prime sur `reset_on_start`.
        startable       : callable(élément)->bool — ce qu'un ▶ de lot SAUTE sans le compter
                          (converter : un job sans `output_format`, réglé plus tard par la modale
                          de lot) ; s'ajoute à `start_only_pending`, ne le remplace pas.
        output_text     : champ TEXTE servi par `batch_download` quand le résultat déclaré est un
                          texte (`RESULT = {'kind': 'text', 'field': …}`, describer généré) —
                          une entrée `.txt` par élément, nommée par `compose_output_name` ;
                          prime sur `output_field`.
        promote_payload : callable(élément)->dict — CE QU'UNE FILLE PROMEUT. Défaut : ses
                          réglages lus du SCHÉMA de l'app (`revisions.settings_snapshot`, la
                          règle de la révision — jamais une liste de champs écrite ici), bornés
                          aux noms du schéma de lot. Le monde Data y déclarera son protocole :
                          même geste, deux charges utiles (`§5ter`).
    ZIP D'UNE APP LATE-BINDING (2026-10-02) — rien à passer : la forme se lit des DÉCLARATIONS.
    Une app dont le format se choisit AU TÉLÉCHARGEMENT (`export_binding='late'` au catalogue —
    describer, reader, transcriber) reçoit un ZIP au format demandé (`?format=`, borné aux
    `export_formats` déclarés, `export_formats.requested_format`), chaque entrée rendue par le
    rendu que l'app a ENREGISTRÉ (`export_formats.export_builder_for`) — les mêmes deux
    déclarations que le bouton ⬇ de la card et celui de la barre de file. Avant : trois vues
    `batch_download` recopiées, chacune avec sa liste de formats en dur et sa graphie `?fmt=`.

    UN FICHIER POUR TOUT LE LOT (2026-11-10, décision de Fabien) — rien à passer non plus :
    `batch_download?combine=1&format=<ext>` sert UN fichier fait des résultats du lot quand l'app
    en DÉCLARE le rendu (`export_formats.register_lot_builder` : les pages d'une partition en une
    partition), pour toute app un PDF quand ces résultats sont des pages, images ou PDF, et pour
    toute app qui rend ses éléments leurs textes réunis
    (`export_formats.combine_lot`). Le lot reste N fois le même traitement ; la combinaison n'en lit que les résultats,
    le lot ENTIER et réussi, dans son ordre — sinon 409 qui le dit. Même route, même garde de
    lecture que le ZIP ; nommé par l'identité du lot (`batch_identity`).

    Chaque élément lu porte `batch_link` (posé par `batch_elements`) : la ligne de liaison en
    forme à liaison, l'élément lui-même en FK directe — `output_name`, `item_label`, `item_extra`
    peuvent donc nommer d'après la ligne (synthesizer : `s.batch_link.output_filename`).
    Les réponses portent `success: True` en plus de leurs compteurs : c'est ce que lisent les
    fronts des apps réelles (reader : `if (!r.ok || !data.success)`).
    """
    schema_names = (() if callable(schema) else
                    tuple(p.get('name') for p in (schema or [])
                          if isinstance(p, dict) and p.get('name')))
    # Le nommage des entrées de ZIP, déclaré ICI une fois, lu aussi par le ZIP de FILE. Seule la
    # fabrique de l'APP l'inscrit (appelée depuis un module de l'app qui porte le modèle, hors
    # tests) : une fabrique construite ailleurs sur le même modèle — un test — ne réécrit pas le
    # nommage de l'app, quel que soit l'ordre de chargement.
    zip_declaration = {'output_name': output_name, 'output_field': output_field,
                       'output_text': output_text, 'item_label': item_label}
    import sys
    caller = sys._getframe(1).f_globals.get('__name__', '')
    owner = work_model._meta.app_config.name
    if (caller == owner or caller.startswith(owner + '.')) and '.tests' not in caller:
        _ZIP_DECLARATIONS[work_model] = zip_declaration
    if reset_on_start is None:
        start_reset = {k: v for k, v in default_reset(progress_field).items()
                       if k not in ('status', 'task_id')}
    else:
        start_reset = reset_on_start if callable(reset_on_start) else dict(reset_on_start)
    dup_reset = (dict(reset_on_duplicate) if reset_on_duplicate is not None
                 else default_reset(progress_field))
    link_kwargs = ({'item_model': item_model, 'fk_name': fk_name} if item_model is not None
                   else {'batch_attr': batch_attr, 'row_field': row_field})

    def _progress(item):
        if progress_of is not None:
            try:
                return int(progress_of(item) or 0)
            except Exception:
                pass
        return int(getattr(item, progress_field, 0) or 0)

    def _label(item):
        return element_label(item, item_label)

    def _batch(request, pk):
        return get_object_or_404(batch_model, pk=pk, user=get_user(request))

    def _batch_edit(request, pk, trace=''):
        # Lancer, régler, promouvoir : le propriétaire OU un COLLABORATEUR du lot (2026-10-03,
        # E1-E5 — `scoping.editable_or_404`). Supprimer garde `_batch` (E2) ; dupliquer lit (`_batch_read`).
        from wama.common.utils.scoping import editable_or_404
        return editable_or_404(batch_model, get_user(request), trace=trace, pk=pk)

    def _members(request, b):
        """Les éléments du lot que CE compte peut voir — tous chez le propriétaire, seulement
        ceux qui lui sont partagés pour un lot reçu (`batch_common.visible_members`, 2026-10-07).
        Le chemin de lecture ET d'écriture des gestes ouverts à un destinataire."""
        from wama.common.utils.batch_common import visible_members
        return visible_members(get_user(request), b, batch_elements(b, work_model))

    def _batch_read(request, pk):
        if read_lookup is not None:
            return read_lookup(get_user(request), pk)
        # LECTURE : le sien OU reçu (partagé avec lui) — `scoping.visible_or_404`, la règle des
        # lectures ; un modèle de lot non partageable garde le lot du propriétaire.
        if hasattr(batch_model.objects, 'visible_to'):
            from wama.common.utils.scoping import visible_or_404
            return visible_or_404(batch_model, get_user(request), pk=pk)
        return _batch(request, pk)

    @require_POST
    def batch_start(request, pk):
        user = get_user(request)
        b = _batch_edit(request, pk)
        if task is None and task_for is None:
            return JsonResponse({'error': 'aucune tâche déclarée pour ce lot'}, status=400)
        try:
            reset = start_reset_for(request) if start_reset_for is not None else start_reset
            passes = passes_asked(request.POST.get('passes'))
            mode = batch_plan.mode_asked(request.POST.get('batch_mode'))
            # Chaque passage se garde comme VERSION (`ROUTE §10.6` 4.5, marche 5) : case du geste,
            # cochée par défaut ; sans objet pour des cards qui ne gardent pas de versions.
            keep = (passes > 1 and revisions.carries_versions(work_model)
                    and request.POST.get('keep_versions', '1') not in ('0', 'false', ''))
            if keep:
                _passes_within_kept_versions(getattr(b, 'user', None) or user, passes)
        except ValueError as refusal:          # des réglages postés avec le ▶, refusés : rien ne part
            return JsonResponse({'error': str(refusal)}, status=400)
        from wama.common.utils.detail_registry import DetailRegistry
        surface = DetailRegistry.surface_or_label(work_model)
        # UN geste pour toutes les cards qu'il lance : AUTO se tranchera une fois pour elles — et UNE
        # répétition : le passage suivant les attendra toutes.
        chosen = batch_plan.gesture(mode, user)
        repeated = batch_plan.repetition(passes, user, mode, keep)
        started, left = [], []
        # Une card DÉSACTIVÉE dans le lot (`card_activity`, 2026-12-20) garde sa place et ne part pas.
        from wama.common.services.card_activity import active_only, nothing_to_launch
        from wama.common.utils.task_skeleton import send_options
        from wama.common.utils.process_control import ALREADY_RUNNING, NOT_FOUND
        members = list(_members(request, b))
        for item in active_only(members):
            # Plusieurs passages demandés : les cards déjà réussies sont justement celles à refaire.
            if start_only_pending and passes == 1 and getattr(item, 'status', '') != 'PENDING':
                continue
            if startable is not None and not startable(item):
                continue
            locked, err = begin_processing(work_model, item.pk, user=user, reset=reset,
                                           passes=repeated, batch_mode=chosen)
            if err:
                # Versions activées, une card dont le résultat n'a pas pu être gardé ne part pas : dit.
                if err not in (NOT_FOUND, ALREADY_RUNNING):
                    left.append({'id': item.pk, 'error': err})
                continue
            if keep and not revisions.versions_on(surface, locked):
                # Garder chaque passage ACTIVE les versions de la card (une contrainte du lot répété).
                revisions.set_versions(surface, locked, True, by='constraint')
            sender = task_for(locked) if task_for is not None else task
            options = send_options(locked)       # le palier du demandeur (T3 (a)) et la file
            t = sender.apply_async((locked.id,), **options) if options else sender.delay(locked.id)
            locked.task_id = t.id
            locked.save(update_fields=['task_id'])
            started.append(locked.id)
        batch_plan.gesture_sent(chosen)
        why = nothing_to_launch(members) if not started else ''
        return JsonResponse({'success': True, 'started': started, 'count': len(started),
                             'batch_mode': mode, **({'left': left} if left else {}),
                             **({'nothing': why} if why else {}),
                             **({'passes': passes, 'keep_versions': keep} if passes > 1 else {})})

    def _posted_settings(request, item):
        """Les réglages postés, lus selon le schéma de CET élément quand il en dépend."""
        item_schema = _schema_of(item)
        names = tuple(p.get('name') for p in (item_schema or [])
                      if isinstance(p, dict) and p.get('name'))
        return read_settings_payload(request, item_schema, names,
                                     held=held_settings([item], item_schema))

    def _write_one(item, data):
        """Pose `data` sur UN élément, sans sauver — LA règle de réglage de l'app : sa fonction
        (`apply_settings`), sinon le chemin déclaratif, puis ses champs dérivés (`after_update`).
        Rend les champs touchés (`None` : tous). Une `ValueError` = réglage refusé."""
        if apply_settings is not None:
            touched = apply_settings(item, dict(data))
            if touched is None:
                if after_update is not None:
                    after_update(item)
                return None
            touched = list(touched)
        else:
            touched = apply_item_settings(item, data, params_fields=params_fields,
                                          options_field=options_field, extra_names=extra_names)
        if touched and after_update is not None:
            touched = list(touched) + [f for f in (after_update(item) or ()) if f not in touched]
        return touched

    def _write_outside_request(item, data):
        """L'écrivain inscrit pour `write_element_settings` : des valeurs venues d'ailleurs qu'un
        formulaire (les `params` d'un nœud du Studio) passent par la MÊME lecture que la requête —
        coercées par le schéma de l'élément, un champ du schéma laissé vide = « ne pas toucher »
        (sauf quand son type en fait une valeur, `param_schema.emptied_values`) —, puis par
        `_write_one`."""
        item_schema = schema(item) if callable(schema) else schema
        names = {p.get('name') for p in (item_schema or []) if isinstance(p, dict)}
        return _write_one(item, settings_from_values(dict(data), item_schema, names,
                                                     held_settings([item], item_schema)))

    if (caller == owner or caller.startswith(owner + '.')) and '.tests' not in caller:
        _SETTINGS_WRITERS[work_model] = _write_outside_request
        _ELEMENT_DECLARATIONS[work_model] = {
            'batch_model': batch_model, 'link': link_kwargs, 'item_extra': item_extra,
            'batch_extra': batch_extra,
            'reset_on_duplicate': dup_reset, 'output_fields': tuple(output_fields),
            'on_delete': on_delete, 'zip': zip_declaration,
            'schema': schema,
            'write': _write_one}

    def _apply_to_elements(request, b, data_for, *, skip=(), scope=batch_settings.KEEP_OWN,
                           replace=()):
        """Pose `data_for(élément)` sur chaque élément du lot qui ne tourne pas (hors `skip`),
        en DEUX TEMPS — poser sur tous, PUIS sauver : un réglage refusé pour un élément n'en
        laisse aucun à moitié réglé. Rend `(nombre d'éléments écrits, None)`, ou
        `(None, réponse 400)` sur un refus. Le SEUL chemin d'écriture des trois gestes de la
        mère (⚙, ↑ promouvoir, ↓ réaligner) : ils ne peuvent pas diverger.

        Les valeurs PROPRES d'une fille (`batch_settings.own_settings` : tirées de SON fichier,
        réglées sur elle) restent les siennes selon `scope`, sauf les réglages que `replace`
        désigne (« remplacer aussi », choisi ligne par ligne) — 2026-11-05, décision de Fabien.
        La référence d'avant le geste dit ce qui est personnalisé."""
        reference = batch_settings.stored(b)
        pending = []                              # (élément, champs touchés ; None = tous, changés, colonnes d'avant)
        pipelines = []                            # (élément, ajout à son pipeline)
        for item in _members(request, b):
            if item.pk in skip or getattr(item, 'status', '') == 'RUNNING':
                continue
            try:
                data = dict(data_for(item))
            except ValueError as refusal:      # une valeur illisible (`settings_from_values`)
                return None, JsonResponse({'error': str(refusal)}, status=400)
            # Ce que la card AJOUTE à son pipeline voyage dans la charge utile (`card_pipelines`,
            # ROUTE §10.6 3.2bis marche 2) : il ne s'écrit pas comme un réglage. Il reste celui de
            # la fille quand le geste garde ses valeurs personnalisées et qu'elle s'en écarte.
            body = data.pop(card_pipelines.PIPELINE_KEY, None)
            if body is not None and not (
                    scope == batch_settings.KEEP_OWN
                    and card_pipelines.PIPELINE_KEY not in set(replace or ())
                    and (card_pipelines.added(item) or {}) != ((reference or {}).get(
                        card_pipelines.PIPELINE_KEY) or {})):
                try:
                    card_pipelines.check_body(item, body)
                except ValueError as refusal:
                    return None, JsonResponse({'error': str(refusal)}, status=400)
                pipelines.append((item, body))
            keep = batch_settings.kept(
                batch_settings.own_settings(item, _schema_of(item), reference), scope, replace)
            data = {k: v for k, v in data.items() if k not in keep}
            # Un réglage SANS OBJET pour cette card ne s'écrit pas sur elle (2026-11-17, Fabien :
            # « si on réaligne toutes les filles sur la card mère […] les pistes séparées ne
            # prendraient-elles pas le réglage ? ») — ni par la ⚙ du lot, ni par promouvoir ou
            # réaligner : la règle de sa ⚙, qui les retire (`inapplicable_settings`).
            # Par `getattr` : un service lancé avant la fonction ne l'a pas (cf. `card_gear`).
            from wama.common.services import process_pipeline
            idle_of = getattr(process_pipeline, 'inapplicable_settings', None)
            idle = set(idle_of(item)) if idle_of else set()
            # Ni ce qui DISTINGUE une variation de ses sœurs (2026-12-21, `WAMA_QUALITE §10.12.1`
            # point 4) : réaligner les variations sur leur mère les rendrait identiques.
            from wama.common.utils import derived_cards
            varied_of = getattr(derived_cards, 'varied_settings', None)
            idle |= set(varied_of(item)) if varied_of else set()
            data = {k: v for k, v in data.items() if k not in idle}
            before = columns_snapshot(item)
            try:
                touched = _write_one(item, data)
            except ValueError as refusal:
                return None, JsonResponse({'error': str(refusal)}, status=400)
            if touched is None or touched:
                # Ce que l'écriture a CHANGÉ (un écrivain qui rend None ne le dit pas) : c'est ce
                # que lit `settings_saved` — la règle de `write_element_settings`.
                pending.append((item, touched,
                                columns_changed(item, before) if touched is None else touched, before))
        for item, touched, changed, before in pending:
            if touched is None:
                item.save()
            else:
                item.save(update_fields=touched)
            settings_saved(item, changed, before=before, user=get_user(request),
                           place=getattr(request, 'gesture_place', 'batch'))
        for item, body in pipelines:
            card_pipelines.set_added_body(item, body or None,
                                          source={'type': 'batch', 'ref': str(b.pk)})
        return len({row[0].pk for row in pending} | {i.pk for i, _b in pipelines}), None

    def _schema_of(item):
        """Le schéma de CET élément, lu UNE fois par geste (retenu sur l'instance) : les réglages
        postés et ses valeurs propres le lisent tous deux."""
        if not callable(schema):
            return schema or []
        if '_wama_batch_schema' not in item.__dict__:
            item.__dict__['_wama_batch_schema'] = schema(item) or []
        return item.__dict__['_wama_batch_schema']

    def _gesture(request, default_scope):
        """Ce que le geste fait des valeurs propres : `(scope, remplacer aussi)` postés — la portée
        (`batch_settings.SCOPES`), et les réglages dont les valeurs propres sont remplacées aussi."""
        raw = read_settings_payload(request, list_names=('replace_own',))
        scope = raw.get('scope') if raw.get('scope') in batch_settings.SCOPES else default_scope
        replace = raw.get('replace_own') or []
        # Une liste, ou ses noms joints par des virgules (`WamaParams.read` : un champ de FormData).
        names = [n for v in ([replace] if isinstance(replace, str) else replace)
                 for n in str(v).split(',')]
        return scope, [n.strip() for n in names if n.strip()]

    def _only(request):
        """Les réglages auxquels le geste se BORNE — ceux de l'étape dont la ⚙ l'a lancé (2026-12-09,
        Fabien : « c'est uniquement les réglages du sous-process qui doivent être réalignés sur tout
        le lot »). Vide : tous, le geste de la card entière."""
        raw = read_settings_payload(request, list_names=('only',)).get('only') or []
        names = [n for v in ([raw] if isinstance(raw, str) else raw) for n in str(v).split(',')]
        return {n.strip() for n in names if n.strip()}

    def _typed(item, data):
        """Des réglages RETENUS (chaînes d'un formulaire, ou valeurs d'une fille) coercés au
        schéma de CET élément quand le schéma en dépend — comme `_posted_settings` le fait
        pour ce qui arrive de la requête."""
        if not callable(schema):
            return data
        try:
            from wama.common.utils.param_schema import coerce_schema_values
            return {**data, **coerce_schema_values(_schema_of(item), data)}
        except Exception:
            return data

    from wama.common.utils.settings_order import in_order

    def _payload_of(item):
        """Ce que CETTE fille promeut — déclaré par l'app, sinon ses réglages selon le schéma."""
        if promote_payload is not None:
            return dict(promote_payload(item) or {})
        return batch_settings.settings_of(item, schema(item) if callable(schema) else schema)

    @require_POST
    def batch_update(request, pk):
        b = _batch_edit(request, pk, trace='regle')
        try:
            # Ce que TOUTES les filles tiennent : sa ⚙ le remontre et le reposte, on ne le rejuge pas.
            shared = (None if callable(schema) else read_settings_payload(
                request, schema, schema_names,
                held=held_settings(list(_members(request, b)), schema)))
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        scope, replace = _gesture(request, batch_settings.KEEP_OWN)
        written, refusal = _apply_to_elements(
            request, b, lambda item: _settings_only(
                shared if shared is not None else _posted_settings(request, item)),
            scope=scope, replace=replace)
        if refusal is not None:
            return refusal
        # La mère RETIENT ce qu'elle vient de poser : c'est la référence que « ↓ réaligner »
        # reposera (`§5ter`). Un schéma par élément : le posté brut, coercé à la relecture.
        # S'AJOUTE à la référence : une ⚙ ne poste plus que ce qu'elle décide (`fillFromBatch`), et
        # ce qu'elle tait n'en sort pas — ni n'y entre : un réglage où les filles divergent reste
        # hors de la référence, « réaligner » ne l'écrase pas.
        posted = _settings_only(shared if shared is not None else read_settings_payload(request))
        # La référence d'avant passe AUSSI par le filtre : une ligne écrite avant lui s'en nettoie.
        batch_settings.remember(b, _settings_only({**(batch_settings.stored(b) or {}), **posted}))
        return JsonResponse({'success': True, 'updated': written, 'batch_id': pk})

    @require_POST
    def batch_promote(request, pk):
        """↑ PROMOUVOIR : les réglages d'UNE fille (`source`) deviennent la référence du lot et
        sont posés sur ses sœurs — n'importe quelle card peut servir de référence (`§5ter`)."""
        b = _batch_edit(request, pk, trace='regle')
        try:
            source_id = int(read_settings_payload(request).get('source') or 0)
        except (TypeError, ValueError):
            source_id = 0
        source = next((i for i in _members(request, b) if i.pk == source_id), None)
        if source is None:
            return JsonResponse({'error': "la card de référence n'appartient pas à ce lot"},
                                status=400)
        payload = _payload_of(source)
        only = _only(request)
        if only:
            # Depuis la ⚙ d'une ÉTAPE : ses seuls réglages deviennent ceux du lot ; la référence
            # garde le reste (fusion, plus bas), le pipeline de la card n'en fait pas partie.
            payload = {k: v for k, v in payload.items() if k in only}
        else:
            # Le pipeline de la fille fait partie de ce qu'elle promeut : son ajout, ou — quand le
            # lot en portait un et qu'elle n'en a pas — son absence (les sœurs reviennent au déclaré).
            added = card_pipelines.added(source)
            if added or (batch_settings.stored(b) or {}).get(card_pipelines.PIPELINE_KEY):
                payload[card_pipelines.PIPELINE_KEY] = added or {}
        if not payload:
            return JsonResponse({'error': "cette card ne porte aucun réglage à promouvoir"},
                                status=400)
        scope, replace = _gesture(request, batch_settings.KEEP_COMPUTED)
        written, refusal = _apply_to_elements(request, b, lambda item: _typed(item, payload),
                                              skip={source.pk}, scope=scope, replace=replace)
        if refusal is not None:
            return refusal
        batch_settings.remember(b, {**(batch_settings.stored(b) or {}), **payload} if only else payload,
                                source_id=source.pk)
        return JsonResponse({'success': True, 'updated': written, 'batch_id': pk,
                             'source': source.pk, 'settings': payload})

    @require_POST
    def batch_realign(request, pk):
        """↓ RÉALIGNER : la référence du lot reposée sur toutes ses filles — les réglages
        individuels s'effacent. Sans référence, le refus le DIT (jamais un grisage muet)."""
        b = _batch_edit(request, pk, trace='regle')
        reference = batch_settings.stored(b)
        if reference is None:
            return JsonResponse({'error': "ce lot n'a pas encore de réglages de référence — "
                                          "réglez-le (⚙) ou promouvez une de ses cards"},
                                status=400)
        scope, replace = _gesture(request, batch_settings.KEEP_COMPUTED)
        reference = _settings_only(reference)
        only = _only(request)
        if only:                                  # depuis la ⚙ d'une étape : ses réglages seuls
            reference = {k: v for k, v in reference.items() if k in only}
        written, refusal = _apply_to_elements(request, b, lambda item: _typed(item, reference),
                                              scope=scope, replace=replace)
        if refusal is not None:
            return refusal
        return JsonResponse({'success': True, 'updated': written, 'batch_id': pk,
                             'settings': reference})

    @require_POST
    def batch_delete(request, pk):
        b = _batch(request, pk)
        # Un lot PARTAGÉ ne part pas (2026-12-23, marche M1 de `WAMA_COLLABORATION §4.8`) : son
        # propriétaire s'en dessaisit, lot et cards ensemble (`card_transfer.relinquish_lot`).
        from wama.common.services.card_transfer import relinquish_lot
        from wama.common.services.lineage import left_to
        from wama.common.services.sharing import RefusDePartage
        from wama.common.utils.item_views import drawn_answer, drawn_too
        owner = get_user(request)
        drawn = left_to(owner, [b, *batch_elements(b, work_model)]) if drawn_too(request) else []
        try:
            relinquished = relinquish_lot(b, work_model)
        except RefusDePartage as refusal:
            return JsonResponse({'error': str(refusal)}, status=409)
        if relinquished is not None and not relinquished.get('partial'):
            return JsonResponse({'success': True, 'deleted': True, 'batch_id': pk, **relinquished,
                                 **drawn_answer(owner, drawn)})
        # Sa référence de réglages, son nom et ce qu'il laissait de côté partent avec lui
        # (`BatchMixin.delete`, quel que soit le déclencheur).
        # Chaque élément par LE geste de retrait, puis le lot resté sans élément (`discard_entry`).
        discard_entry(b, work_model, on_delete=on_delete)
        return JsonResponse({'success': True, 'deleted': True, 'batch_id': pk, **(relinquished or {}),
                             **drawn_answer(owner, drawn)})

    @require_POST
    def batch_duplicate(request, pk):
        from django.db import transaction
        from wama.common.services.light_inputs import InputUnreachable
        from wama.common.utils.batch_common import lot_fields
        from wama.common.utils.media_paths import copies_undone_on_failure
        user = get_user(request)
        src = _batch_read(request, pk)              # le sien OU reçu, comme une card : la copie est à soi (2026-12-30)
        kw = {'user': user, 'total': 0, **lot_fields(batch_extra, src, user)}
        try:
            with copies_undone_on_failure(), transaction.atomic():
                new_b = batch_model.objects.create(**kw)
                idx = 0
                for item in _members(request, src):
                    new = duplicate_instance(instance=item, for_user=user, reset_fields=dup_reset,
                                             clear_fields=list(output_fields))
                    extra = item_extra(new, item) if item_extra is not None else None
                    attach_to_batch(new, new_b, idx, item_extra=extra or None, **link_kwargs)
                    idx += 1
                new_b.total = idx
                new_b.save(update_fields=['total'])
        except InputUnreachable as exc:             # reçu, et une entrée n'est plus que chez son propriétaire
            return JsonResponse({'error': str(exc)}, status=409)
        reference = batch_settings.stored(src)
        if reference is not None:                 # la copie hérite de la référence du lot
            batch_settings.remember(new_b, reference)
        name = batch_identity.label_of(src)
        if name:                                  # et de son nom, marqué comme copie
            batch_identity.rename(new_b, f'{name} (copie)')
        return JsonResponse({'success': True, 'id': new_b.id, 'batch_id': new_b.id})

    def _combined(request, b):
        """`?combine=1` : UN fichier fait des résultats du lot, au format demandé — le rendu que
        l'app DÉCLARE (`export_formats.register_lot_builder`, 2026-11-10), sinon le PDF de ses
        pages (`export_formats.combine_lot`). Le lot se combine
        ENTIER (tous les éléments, tous réussis), dans son ordre ; un refus dit pourquoi."""
        import os
        from wama.common.services import batch_identity
        from wama.common.utils.export_formats import attachment, combine_lot, combined_formats
        from wama.common.utils.output_naming import compose_output_name
        app = work_model._meta.app_label
        items = list(_members(request, b))
        formats = combined_formats(app, items)
        if not formats:
            return JsonResponse({'error': 'ce lot ne se combine pas en un seul fichier'}, status=404)
        # « Le lot a-t-il réussi ? » : la règle de `batch_status` (`lot_overview`), jamais une autre.
        _counts, overall = lot_overview([getattr(i, 'status', '') for i in items], b.total or len(items))
        missing = [_label(i) for i in items if getattr(i, 'status', '') != 'SUCCESS']
        if overall != 'SUCCESS':
            return JsonResponse({'error': "le lot ne se combine qu'entier : tous ses éléments "
                                          "doivent avoir réussi", 'not_done': missing}, status=409)
        asked = str(request.GET.get('format') or '').lower().lstrip('.')
        fmt = asked if asked in formats else formats[0]
        built = combine_lot(app, items, fmt, item_label=item_label)
        if not built:
            return JsonResponse({'error': f'combinaison impossible au format {fmt}'}, status=422)
        ext, data = built
        title = batch_identity.display_title(batch_identity.identify([(b, items)])[0])
        # L'extension est passée avec le titre : `compose_output_name` coupe celle de son
        # `source_name`, et un titre à point (« Sonate Op. 27 ») y perdrait sa fin.
        stem = os.path.splitext(compose_output_name(app=app, source_name=f'{title}.{ext}'))[0]
        return attachment(data, ext, stem)

    @require_GET
    def batch_download(request, pk):
        b = _batch_read(request, pk)
        if request.GET.get('combine'):
            return _combined(request, b)
        from wama.common.utils.export_formats import export_builder_for, is_late_binding
        app = work_model._meta.app_label
        render = export_builder_for(app) if is_late_binding(app) else None
        # Rien de servable : ni rendu, ni texte, ni sortie DÉCLARÉE, ni champ servi.
        # Le CONTENU choisi au menu du lot (2026-11-27) : l'entrée, une sortie d'étape, ou tout.
        content = request.GET.get('content') or (
            f"output:{request.GET['output']}" if request.GET.get('output') else '')
        if content:
            from wama.common.utils.batch_common import card_label_of
            archive = ResultArchive()
            try:
                fmt = archive.add_contents(work_model, _members(request, b), request, content,
                                           zip_declaration, folder_of=card_label_of)
            except ValueError:
                return JsonResponse({'error': f'contenu inconnu : {content}'}, status=400)
            buf = archive.zip()
            fmt = fmt or content.replace(':', '_')
        else:
            served = output_text or output_field
            if (render is None and not _surface_of(work_model)
                    and not any(f.name == served for f in work_model._meta.get_fields())):
                return JsonResponse({'error': 'aucune sortie fichier pour ce lot'}, status=404)
            buf, fmt = zip_elements(work_model, _members(request, b), request, zip_declaration)
        name = (zip_name(b) if callable(zip_name) else zip_name) or (
            # L'idiome MESURÉ des trois apps late-binding : le format et le jour dans le nom.
            f"batch_{app}_{b.id}_{fmt}_{datetime.date.today()}.zip" if render is not None
            else f"{batch_model._meta.app_label}_batch_{b.id}.zip")
        if content:
            # Le contenu dans le nom : deux archives du même lot ne s'écrasent pas au téléchargement.
            import os
            stem, ext = os.path.splitext(name)
            name = f"{stem}_{content.replace(':', '_')}{ext or '.zip'}"
        return FileResponse(buf, as_attachment=True, filename=name)

    @require_GET
    def batch_status(request, pk):
        """État d'un lot — la FORME est celle MESURÉE sur les cinq apps qui l'exposent
        (describer, transcriber, reader, enhancer, synthesizer) : `counts` en minuscules
        {success, running, pending, failure}, `items` [{id, filename, status, progress, error}],
        `status` global (SUCCESS si tout a réussi ; RUNNING si un tourne ; FAILURE si plus rien
        n'attend et qu'un a échoué ; PENDING sinon)."""
        b = _batch_read(request, pk)
        items = _members(request, b)
        rows = []
        for i in items:
            status = getattr(i, 'status', '') or ''
            rows.append({'id': i.id, 'filename': _label(i), 'status': status,
                         'progress': _progress(i),
                         'error': (getattr(i, 'error_message', '') or None)
                                  if status == 'FAILURE' else None})
        # Un lot REÇU se compte sur ce que ce compte en voit (`_members`), jamais sur le total
        # du propriétaire.
        total = (b.total or len(items)) if b.user_id == get_user(request).pk else len(items)
        counts, overall = lot_overview([r['status'] for r in rows], total)
        return JsonResponse({'batch_id': pk, 'status': overall, 'total': total,
                             'counts': counts, 'items': rows})

    views = {
        'batch_start': batch_start,
        'batch_update': in_order(batch_update),
        'batch_delete': batch_delete,
        'batch_duplicate': batch_duplicate,
        'batch_download': batch_download,
        'batch_status': batch_status,
        'batch_promote': batch_promote,
        'batch_realign': batch_realign,
    }
    for name, view in views.items():         # ce que lit la garde des apps d'un lot REÇU, comme pour un élément (`item_views`)
        view.element_model, view.needs_only_read = batch_model, ('POST',) if name in ('batch_delete', 'batch_duplicate') else ()
    # Les gestes du lot, retenus avec la déclaration de l'élément (2026-11-02) : les outils de
    # l'assistant (`tool_api.*_batch`) appellent LA vue que le bouton poste — une app à deux
    # familles de lots (l'enhancer : image et audio) y est sans nom de route à reconstruire.
    if work_model in _ELEMENT_DECLARATIONS:
        _ELEMENT_DECLARATIONS[work_model]['batch_views'] = views
    return views
