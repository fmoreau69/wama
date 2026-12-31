"""
Révisions et versions d'un élément — la brique de la marche 8a (`WAMA_COLLABORATION.md §7.1`).

UNE RÉVISION ET UNE VERSION ne sont pas la même chose (règle ferme de Fabien, 2026-12-03) :
  - une RÉVISION est la TRACE d'un passage : réglages, modèles, empreinte des sorties. Automatique
    et légère, elle ne garde aucun contenu ; une relance remplace le résultat, comme toujours ;
  - une VERSION est une révision que l'utilisateur a GARDÉE (`ItemRevision.kept`, `keep_version`) : son
    contenu entier reste. « Créer une nouvelle version à la relance est un choix explicite de
    l'utilisateur. On ne le fait pas par défaut, ça évite d'empiler des couches de fichiers pour rien. »
    Une card sans version ne voit rien de tout cela.
UNE CORRECTION DE LA PAGE D'ÉDITION garde le seul champ qu'elle a écrit (2026-11-16) : c'est l'historique
de cette page (« Reprendre »), pas une version de la card. La marque le dit depuis le 2026-12-04 ; déduite
du contenu gardé, elle montrait des versions à demi vides sur des cards où personne n'en avait demandé.
CE QU'UNE VERSION GARDE : tout ce que la card portait — ses résultats en valeur (`keep_values`) ou en fichier
POINTÉ (`KeptOutputsMixin`), sorties intermédiaires comprises ; ses faits, sa consigne, les fichiers de ses
entrées (désignés, jamais copiés) et les lignes de ses process. AUCUN FICHIER N'EST COPIÉ (règle de Fabien
du 2026-12-21, qui généralise celle des pistes séparées du 2026-12-04 et celle du contenu inchangé du
2026-12-02) : une version pointe le fichier de son passage, et le passage suivant écrit un NOUVEAU fichier —
le squelette met de côté ce qu'une version pointe avant d'écrire (`queue_duplication.set_aside_shared`).
VOIR une version, c'est voir la card telle qu'elle était : `item_at` rend l'élément portant cet état, que
l'aperçu et le détail communs lisent sans rien savoir d'elle. La REPRENDRE (`restore_version`) remet cet
état dans la card, comme un passage de plus ; la version reste.
L'ÉTAT DE TRAVAIL : une app qui le DÉCLARE (`keep_outputs` : le Writer ajuste sa mise en forme à partir
de la précédente) pointe le DERNIER état produit, marqué `working` (la « copie de travail » jusqu'au
2026-12-21). Le passage suivant le remplace ; ce n'est pas une version.
COMBIEN EN GARDER — toutes, sauf si le compte a une limite (`accounts.limits`, `kept_versions`, 0
par défaut) : au-delà le contenu part, la révision reste et le dit (`purged`). Une version se supprime
aussi à la main (`delete_version`). Une card supprimée emporte ses versions (`forget`).

AUCUNE APP N'ÉCRIT SA RÈGLE ICI. Ce qu'on garde d'un élément se DÉRIVE :
  - ses réglages, du schéma de paramètres de son domaine (`app_modes.element_schema`, params de
    contexte `item`) —
    même règle de lecture que `card_gear.gear_data` : la colonne homonyme, sinon le conteneur
    JSON `options` de l'idiome params_storage (`views_gen`) ;
  - ses fichiers, de ses `FileField` ;
  - son RÉSULTAT (2026-12-02, reste 1 de §7.2), de ce que sa spec de détail nomme résultat
    (`result_file`, `result_files`, `result_text`) et des champs CONTENU que la glu a écrits —
    jamais une date ni une entrée —, plus l'empreinte que chaque process déclare de sa sortie
    (`result_fields`, `fingerprint_references`).
La capture est posée UNE fois, dans le squelette de tâche commun (`task_skeleton`), à côté du
signal `produit` de `RunOutcome` auquel la révision se rattache.

RÈGLE D'INTÉGRATION — best-effort ABSOLU pour l'écriture, comme `run_outcome.record` : une
révision manquée est une trace perdue ; une exception levée ici ferait échouer une tâche qui a
réussi.
"""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar

logger = logging.getLogger(__name__)

#: Nom du conteneur JSON des réglages hors colonnes (idiome params_storage, `views_gen`).
OPTIONS_CONTAINER = 'options'
#: Ce qui décrit le TRAITEMENT d'une card, pas son résultat.
RUN_FIELDS = frozenset({'status', 'progress', 'task_id', 'error_message'})
#: La référence d'une révision qui dit DE QUOI est né son résultat quand la card a changé de fichier depuis
#: (`note_source`) : `{at, files, facts, inputs, reference}`. Ni `field` ni `path`, comme l'empreinte d'un process.
MADE_FROM = 'made_from'
#: Suffixe d'une entrée de `kept_outputs` qui garde un fichier d'ENTRÉE d'une version (`hold_sources`).
SOURCE_SUFFIX = '/source'


def json_safe(value):
    """Une valeur de réglage telle qu'un JSONField la gardera (Decimal, date… → chaîne ; un
    champ fichier → son chemin). Publique depuis le 2026-10-02 : la photo des réglages d'un
    process (`process_runs.snapshot`) écrit ses valeurs par la même règle que la révision."""
    from django.core.serializers.json import DjangoJSONEncoder
    try:
        return json.loads(json.dumps(value, cls=DjangoJSONEncoder))
    except (TypeError, ValueError):
        return str(value)


def _concrete_field_names(model) -> set:
    return {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}


def settings_snapshot(app_id: str, item) -> dict:
    """Réglages de `item` à cet instant, dérivés du schéma de SON DOMAINE (`app_modes.element_schema`).
    `{}` sans schéma. `app_id` ne choisit plus le schéma : sous la clé du domaine (`enhancer.audio`) il n'y en
    avait aucun, sous l'app c'était le schéma principal — une card audio gardait des versions SANS
    réglages, une vidéo de l'imager ceux de l'image (revérification du 2026-12-14, mesuré : 20 cards
    réelles sur trois apps à plusieurs domaines, aucune autre)."""
    from wama.common.utils.app_modes import element_schema
    from wama.common.utils.param_schema import _pget

    columns = _concrete_field_names(type(item))
    container = {}
    if OPTIONS_CONTAINER in columns:
        container = getattr(item, OPTIONS_CONTAINER, None) or {}
        if not isinstance(container, dict):
            container = {}
    snapshot = {}
    for param in element_schema(item):
        if 'item' not in (_pget(param, 'contexts') or ()):
            continue
        name = _pget(param, 'name')
        if not name:
            continue
        if name in columns:
            snapshot[name] = json_safe(getattr(item, name, None))
        elif name in container:
            snapshot[name] = json_safe(container[name])
    return snapshot


def text_fingerprint(value) -> str:
    """Empreinte d'une sortie qui est un TEXTE (pas un fichier) — celle des révisions, et celle
    qu'un process déclare pour périmer son aval (`output_fingerprint`, `task_skeleton`)."""
    import hashlib
    return hashlib.sha256(str(value).encode('utf-8')).hexdigest()


def _columns(model) -> dict:
    return {f.name: f for f in model._meta.concrete_fields}


def _value_fingerprint(item, name: str) -> str:
    """Empreinte d'un résultat qui n'est pas UN fichier : sa valeur ou, pour une liste de fichiers (les
    images d'une génération), le contenu de ceux-ci — une relance les réécrit aux mêmes chemins."""
    import os

    from django.conf import settings

    from wama.common.utils.provenance import sha256_of
    paths = _listed(item, name)
    return text_fingerprint([sha256_of(os.path.join(settings.MEDIA_ROOT, rel)) for rel in paths] if paths
                            else getattr(item, name, None))


def output_references(item, fields=None) -> list:
    """`[{field, path, sha256}]` des SORTIES de `item`.

    `fields` = les champs que le traitement vient d'écrire (clés `fields` du retour de la glu,
    que le squelette connaît) : eux seuls sont des sorties. Un FileField y est référencé par son
    chemin, un champ texte par l'empreinte de sa valeur (`path` vide). Sans `fields`, repli :
    tous les FileField non vides — ce qui compte aussi les ENTRÉES (mesuré le 2026-10-01 : la
    1ʳᵉ révision du Writer portait son document de référence comme sortie, et pas le document
    produit, qui vit dans `result_text`)."""
    from django.db.models import FileField

    from wama.common.utils.provenance import sha256_of

    by_name = _columns(type(item))
    refs = []
    for field in (by_name.values() if fields is None else
                  [by_name[n] for n in fields if n in by_name]):
        if not isinstance(field, FileField):
            value = getattr(item, field.name, None)
            if fields is not None and value not in (None, ''):
                refs.append({'field': field.name, 'path': '', 'sha256': _value_fingerprint(item, field.name)})
            continue
        value = getattr(item, field.name, None)
        name = getattr(value, 'name', '') or ''
        if not name:
            continue
        try:
            full_path = value.path
        except Exception:        # stockage sans chemin local : on garde la référence seule
            full_path = None
        refs.append({'field': field.name, 'path': name,
                     'sha256': sha256_of(full_path) if full_path else ''})
    return refs


#: Les clés du schéma canonique de détail qui nomment le RÉSULTAT d'un élément
#: (`docs/construction/ui/INSPECTOR_DETAIL_FIELDS.md`) — lues, jamais recopiées par app.
RESULT_DETAIL_KEYS = ('result_file', 'result_files', 'result_text', 'result_data')


def _is_content_field(field) -> bool:
    """Un champ qui porte un CONTENU : un fichier, un texte, une structure JSON. Un champ
    SCALAIRE (date, nombre, booléen, choix court) qu'écrit une glu est un FAIT sur le résultat
    (`finished_at`, `output_file_size`, `used_backend`), pas le résultat."""
    from django.db.models import FileField, JSONField, TextField
    return isinstance(field, (FileField, TextField, JSONField))


def _named_result_fields(app_id: str, item) -> list:
    """Les champs que l'app DÉCLARE comme son résultat : les `RESULT_DETAIL_KEYS` de sa spec de
    détail (`detail_registry.register_app_detail_spec`) — un nom ou une liste de noms ; une forme
    calculée (`when_any`, `const`) ne désigne aucun champ. Une app à adapter code n'en déclare pas."""
    from wama.common.utils.detail_registry import DetailRegistry
    entry = DetailRegistry.get(app_id)
    if entry is None or entry.get('model') is not type(item):
        surface = DetailRegistry.surface_of(type(item))
        entry = DetailRegistry.get(surface) if surface else None
    spec = (entry or {}).get('spec') or {}
    names = []
    for key in RESULT_DETAIL_KEYS:
        form = spec.get(key)
        for name in ([form] if isinstance(form, str) else
                     form if isinstance(form, (list, tuple)) else ()):
            if isinstance(name, str) and name not in names:
                names.append(name)
    return names


def result_fields(app_id: str, item, written=None) -> list:
    """Les champs qui portent le RÉSULTAT que `item` vient de recevoir — ce qu'une révision note
    (reste 1 de `WAMA_COLLABORATION §7.2`, 2026-11-30 : « jamais une date ni une entrée ») :
      • ceux que l'app DÉCLARE comme son résultat (`_named_result_fields`), même quand la glu
        les écrit elle-même sans les rendre dans `fields` (le texte du Transcriber) ;
      • ceux que la glu a ÉCRITS (`written`, les `fields` de ses process) et qui portent un
        CONTENU (`_is_content_field`) — une sortie intermédiaire (la partition extraite du composer,
        les détections de l'anonymizer) est un résultat, une date ne l'est pas.
    Un champ vide (fichier sans nom, texte ou liste vides) ne l'est pas : il ne dit rien."""
    by_name = _columns(type(item))
    names = [n for n in _named_result_fields(app_id, item) if n in by_name]
    names += [n for n in (written or ()) if n in by_name and n not in names
              and _is_content_field(by_name[n])]

    from django.db.models import FileField

    def filled(name):
        value = getattr(item, name, None)
        if isinstance(by_name[name], FileField):
            return bool(getattr(value, 'name', ''))
        return value not in (None, '', [], {})
    return [n for n in names if filled(n)]


def result_values(item, fields) -> dict:
    """`{champ: valeur}` des résultats de `fields` qui ne sont PAS des fichiers — ce que la révision
    GARDE elle-même (`keep_values`), comme une correction à la main (2026-12-02, seconde moitié du
    reste 1 : une relance du Transcriber écrasait la passe d'avant). Un fichier garde sa copie
    par `keep_files`, selon la déclaration de l'app."""
    from django.db.models import FileField
    by_name = _columns(type(item))
    return {n: getattr(item, n, None) for n in fields or ()
            if n in by_name and not isinstance(by_name[n], FileField)}


#: La clé d'une référence de révision qui porte l'EMPREINTE qu'un process a déclarée
#: (`output_fingerprint` du contrat de glu, `task_skeleton`) — un résultat qui n'est pas un seul
#: champ (le texte ET les tours de parole d'une transcription). Une telle référence n'a ni `field`
#: ni `path` : seule une autre révision s'y compare.
PROCESS_KEY = 'process'


def fingerprint_references(fingerprints) -> list:
    """`[{process, path: '', sha256}]` des empreintes `{clé du process: empreinte}` que les process
    joués ont déclarées. La clé vide est celle d'une glu sans pipeline."""
    return [{PROCESS_KEY: str(key or ''), 'path': '', 'sha256': str(value)}
            for key, value in (fingerprints or {}).items() if value]


def _target(app_id: str, item) -> dict:
    """La ligne d'une card : son APP (la clé d'un domaine, `enhancer.audio`, range l'app — le
    domaine se lit sur `object_type`, D1 du 2026-12-14), son type et sa clé."""
    from wama.common.utils.app_modes import surface_app
    return {'app': surface_app(app_id or ''), 'object_type': type(item).__name__,
            'object_id': getattr(item, 'pk', None) or 0}


@contextmanager
def _alone(item):
    """Une écriture des versions de `item` à la fois : la ligne de la card est verrouillée le temps de
    la transaction. Une correction à la main enregistrée pendant qu'une tâche finit, et les deux
    réécrivaient la même liste — la seconde effaçait l'entrée de la première."""
    from django.db import transaction
    with transaction.atomic():
        type(item)._base_manager.select_for_update().filter(pk=item.pk).values_list('pk').first()
        yield


def record_revision(app_id: str, item, *, origin: str = 'process', user=None, outcome=None,
                    model_keys=None, instruction: str = '', output_fields=None, values=None,
                    fingerprints=None, settings=None, measures=None, working=False):
    """Donne à `item` sa révision suivante. Rend la ligne créée, ou None si rien n'a pu
    être écrit (best-effort : ne lève jamais). `output_fields` : cf. `output_references`.
    `values` : `{champ: valeur}` des sorties de DONNÉE dont la valeur se GARDE dans la révision
    (`keep_values`) — une correction à la main d'un champ qui n'est pas un fichier.
    `fingerprints` : `{process: empreinte}` déclarées par les process (`fingerprint_references`).
    `settings` : les réglages de cet état quand ce ne sont pas ceux d'à présent.
    `measures` : la mesure de ce passage contre la référence de la card (`result_evaluation.measured`).
    `working` : la trace d'un PASSAGE — ses fichiers ne se gardent qu'en copie de travail (`keep_files`)."""
    try:
        from django.db import IntegrityError, transaction
        from django.db.models import Max

        from wama.common.models import ItemRevision

        target = _target(app_id, item)
        row = dict(
            origin=origin,
            user=user if user is not None else getattr(item, 'user', None),
            outcome=outcome,
            model_keys=[str(k) for k in (model_keys or []) if k],
            instruction=instruction or '',
            settings=settings_snapshot(app_id, item) if settings is None else settings,
            measures=measures or None,
            conditions=_conditions(model_keys) if working and origin == ItemRevision.ORIGIN_PROCESS else None,
        )
        references = keep_values(output_references(item, output_fields), values)
        revision = None
        with _alone(item):
            outputs = (share_values(app_id, item, references) + fingerprint_references(fingerprints)
                       + _still_made_from(app_id, item, origin))
            # Le verrou suffit entre écrivains de versions ; la contrainte d'unicité reste le filet.
            for _attempt in range(3):
                last = (ItemRevision.objects.filter(**target)
                        .aggregate(n=Max('number'))['n']) or 0
                try:
                    with transaction.atomic():
                        revision = ItemRevision.objects.create(number=last + 1, outputs=outputs,
                                                               **target, **row)
                        break
                except IntegrityError:
                    continue
            if revision is not None:
                keep_files(app_id, item, revision, working=working)
        if revision is None:
            logger.warning("[revisions] numéro introuvable pour %s", target)
            return None
        apply_limit(app_id, item)
        if origin != ItemRevision.ORIGIN_PROCESS:            # un passage : le squelette le dit une fois la card rendue
            from wama.common.services import fork_follow
            fork_follow.changed(item)
        return revision
    except Exception as exc:
        logger.debug("[revisions] révision non enregistrée (%s: %s)", type(exc).__name__, exc)
        return None


def _conditions(model_keys):
    """Les conditions du passage qui vient de finir dans CE processus ; None quand rien ne les dit."""
    try:
        from wama.common.services.pass_conditions import conditions_of
        return conditions_of(model_keys) or None
    except Exception as exc:
        logger.debug("[revisions] conditions du passage non lues (%s: %s)", type(exc).__name__, exc)
        return None


def _noted_fields(app_id: str, item) -> list:
    """Les champs que les révisions de `item` ont notés comme résultats : ce que ses passages ont écrit,
    sorties intermédiaires comprises."""
    names = []
    for outputs in revisions_of(app_id, item).values_list('outputs', flat=True):
        for ref in outputs or []:
            if ref.get('field') and ref['field'] not in names:
                names.append(ref['field'])
    return names


def _result_names(app_id: str, item) -> list:
    """Tous les champs où la card peut porter un résultat : ceux que ses passages ont notés, que ses process
    déclarent rendre, et les contenus dont une copie de la card repart sans (`element_declaration`) — la
    seule trace d'un résultat d'avant les révisions (la transcription et les images-clés du Describer)."""
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.batch_views import element_declaration
    columns = _columns(type(item))
    declared = element_declaration(type(item)) or {}
    pipeline = pipeline_of(item)
    others = [*(declared.get('output_fields') or ()),
              *(pipeline.produced_fields(item) if pipeline is not None else ()),
              *(declared.get('reset_on_duplicate') or {})]
    return [n for n in dict.fromkeys([*_named_result_fields(app_id, item), *_noted_fields(app_id, item),
                                      *(n for n in others if n in columns and _is_content_field(columns[n]))])
            if n in columns and n not in RUN_FIELDS]


def _noted_shas(app_id: str, item) -> dict:
    """`{champ: empreinte}` de ce que la dernière révision qui a noté ce champ y a lu."""
    noted = {}
    for outputs in revisions_of(app_id, item).values_list('outputs', flat=True):
        for ref in outputs or []:
            if ref.get('field'):
                noted.setdefault(ref['field'], ref.get('sha256') or '')
    return noted


def _result_revision(app_id: str, item, references: list):
    """La révision dont le résultat PRÉSENT de `item` est l'état : la dernière, quand rien n'a changé
    depuis ce qu'elle et les précédentes ont noté ; None quand il a été retouché sans trace (une page à
    enregistrement automatique pas encore « Terminée »). Une empreinte absente ne contredit rien."""
    noted = _noted_shas(app_id, item)
    for ref in references:
        known = noted.get(ref['field'])
        if known and ref.get('sha256') and known != ref['sha256']:
            return None
    return current_revision(app_id, item)


def note_measures(app_id: str, item, measures) -> None:
    """Pose `measures` (`result_evaluation.measured`) sur le passage dont le résultat PRÉSENT est l'état : une
    référence arrive souvent après lui. Rien quand ce résultat a été retouché depuis. Ne lève jamais."""
    try:
        from wama.common.models import ItemRevision
        revision = _result_revision(app_id, item, output_references(item, result_fields(app_id, item)))
        if revision is not None:
            ItemRevision.objects.filter(pk=revision.pk).update(measures=measures or None)
    except Exception as exc:
        logger.debug("[revisions] mesure non rattachée au passage (%s: %s)", type(exc).__name__, exc)


def _facts(app_id: str, item, results) -> dict:
    """Les FAITS de la card à côté de son résultat et de ses réglages : ce que le passage a écrit (moteur
    employé, durées, tailles, dates), sa consigne, le chemin de ses fichiers d'entrée."""
    from wama.common.services.result_evaluation import evaluation_spec
    from wama.common.utils.output_formats import NATIVE_FIELD
    spec = evaluation_spec(app_id)
    aside = {*results, *settings_snapshot(app_id, item), KEPT_FIELD, NATIVE_FIELD, OPTIONS_CONTAINER,
             # La référence est celle que la card porte AUJOURD'HUI : on y mesure toutes ses versions.
             *((spec.reference_field,) if spec else ())}
    return {name: json_safe(getattr(item, name)) for name, field in _columns(type(item)).items()
            if not field.is_relation and not field.primary_key and name not in aside}


def _reference_name(app_id: str, item) -> str:
    """Le fichier de la référence contre laquelle cette card se mesure ; '' sans."""
    from wama.common.services.result_evaluation import evaluation_spec
    spec = evaluation_spec(app_id)
    return (getattr(getattr(item, spec.reference_field, None), 'name', '') or '') if spec else ''


def _files_now(app_id: str, item) -> list:
    """Les fichiers dont la card travaille, port par port — sans sa référence, qui la mesure et ne la fait pas."""
    from wama.common.utils.port_fields import ranked_files
    reference = _reference_name(app_id, item)
    return [[port, rank, value.name] for port, rank, value in ranked_files(item) if value.name != reference]


def other_file(app_id: str, item, revision) -> str:
    """Le nom du fichier qui a fait `revision` quand la card en porte un autre aujourd'hui ; '' sinon."""
    import os
    files, now = (revision.kept or {}).get('files'), _files_now(app_id, item)
    gone = [one[2] for one in files or () if one not in now]
    return os.path.basename(gone[0]) if gone else ''


def _made_from(revision) -> dict:
    return next((ref[MADE_FROM] for ref in (revision.outputs if revision else None) or [] if MADE_FROM in ref), {})


def _origins(item) -> list:
    """D'où venaient les fichiers de la card (`InputProvenance`) : une version reprise les rend avec eux."""
    from wama.common.models import InputProvenance
    from wama.common.services.process_runs import address
    at = address(item)
    return [_row_data(row, at) for row in InputProvenance.objects.filter(**at)]


def _still_made_from(app_id: str, item, origin: str) -> list:
    """Une révision de plus sur un résultat qui vient TOUJOURS de l'ancien fichier (`note_source`) le redit : une
    correction, ou un passage qui n'a rejoué que l'aval (un résumé). Un passage qui a refait le résultat n'en dit rien,
    une version reprise non plus : elle a rendu son fichier à la card."""
    from wama.common.models import ItemRevision
    made = _made_from(current_revision(app_id, item))
    if not made or origin == ItemRevision.ORIGIN_RESTORED or made.get('files') == _files_now(app_id, item):
        return []
    from wama.common.services.process_pipeline import pipeline_of
    if (origin == ItemRevision.ORIGIN_PROCESS and pipeline_of(item) is None) or _made_again(item, made):
        return []
    return [{'path': '', MADE_FROM: made}]


def _made_again(item, made: dict) -> bool:
    """Le résultat a-t-il été refait depuis que la card a changé de fichier (`AppPipeline.made_again`) ? Une card sans
    étapes ne le dit que par la révision de son passage."""
    from django.utils.dateparse import parse_datetime
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(item)
    return pipeline is not None and pipeline.made_again(item, parse_datetime(made['at']))


def results_of_another_file(app_id: str, items) -> set:
    """Les pk de celles des cards `items` (d'un même modèle) dont le résultat PRÉSENT vient d'un fichier qu'elles ne
    portent plus : lisible, périmé, jamais pris pour celui du fichier neuf — ni mesuré contre sa référence, ni fusionné.
    Une requête pour toutes. Une version qu'on regarde (`item_at`) porte le sien : elle n'y est jamais."""
    items = {item.pk: item for item in items if not getattr(item, 'version_shown', None)}
    return {row.object_id for row in current_revisions(app_id, items.values(), only=('outputs',))
            if (made := _made_from(row)) and made.get('files') != _files_now(app_id, items[row.object_id])
            and not _made_again(items[row.object_id], made)}


def note_source(app_id: str, item) -> None:
    """Avant que la card change de FICHIER (`services/card_inputs`) : le passage dont elle porte le résultat retient ce
    qui l'a fait — ses fichiers, ce que la card savait d'eux, sa référence. Gardé plus tard comme version, ce résultat
    dira le sien, jamais celui du fichier arrivé depuis. Rien sans résultat ; un second changement ne réécrit rien."""
    from wama.common.services import setting_tracks
    from wama.common.utils.port_fields import input_rows
    names = _result_names(app_id, item)
    fields = result_fields(app_id, item, names)
    if not fields:
        return
    revision = current_revision(app_id, item) or record_revision(app_id, item, output_fields=fields)
    if revision is None or _made_from(revision):
        return
    from django.utils import timezone
    from wama.common.services.process_runs import address
    at = address(item)
    revision.outputs = [*(revision.outputs or []), {'path': '', MADE_FROM: {
        'at': timezone.now().isoformat(),
        'files': _files_now(app_id, item), 'facts': _facts(app_id, item, names),
        'reference': _reference_name(app_id, item),
        'tracks': setting_tracks.tracks_of(item), 'track_bases': setting_tracks.bases_of(item),
        'inputs': [_row_data(row, at) for row in input_rows(item)], 'origins': _origins(item)}}]
    revision.save(update_fields=['outputs'])


def hold_sources(app_id: str, item) -> None:
    """Avant que la card change de FICHIER : chaque version déjà gardée tient désormais elle-même les fichiers qui l'ont
    faite et sa référence — la card ne les tiendra plus. Tenus comme ses résultats (`kept_outputs`, donc connus de tout
    ce qui demande « quelqu'un porte-t-il ce fichier ? »), ils ne sont ni annoncés inutilisés ni effacés."""
    if not hasattr(item, KEPT_FIELD):
        return
    for revision in revisions_of(app_id, item).filter(kept__isnull=False):
        _hold_source(item, revision, _reference_name(app_id, item), _origins(item))


def _hold_source(item, revision, reference: str, origins) -> None:
    """Une version tient ses fichiers d'entrée et la référence de ce temps-là ; déjà faite, elle garde les siens."""
    kept = revision.kept
    if 'reference' in kept:
        return
    paths = dict.fromkeys(name for name in [*(one[2] for one in kept.get('files') or ()), reference] if _on_disk(name))
    held = [{'path': rel, 'field': f'{at}{SOURCE_SUFFIX}', 'revision': revision.number, 'sha256': ''}
            for at, rel in enumerate(paths)]
    revision.kept = {**kept, 'reference': reference, 'origins': list(origins or ()),
                     'fields': sorted({*(kept.get('fields') or ()), *(entry['field'] for entry in held)})}
    revision.save(update_fields=['kept'])
    if held:
        _write_entries(item, _kept_entries(item) + held)


def linked_rows(model) -> list:
    """Les relations dont les LIGNES font partie du résultat d'une card : celles qui n'existent que pour elle, en nombre, et partent avec elle (les tours de parole
    d'une transcription). Lues du modèle — sa ligne de lot est unique, une card dérivée lui survit."""
    from django.db.models import CASCADE
    return [rel for rel in model._meta.related_objects if rel.one_to_many and rel.on_delete is CASCADE]


def _row_data(row, address) -> dict:
    """Une ligne rattachée à la card (process, entrée, tour de parole) telle qu'une version la garde — sans
    son adresse."""
    return {f.name: json_safe(f.value_from_object(row)) for f in row._meta.concrete_fields
            if not f.is_relation and not f.primary_key and f.name not in address}


def _row_from(model, data: dict, address: dict):
    columns = _columns(model)
    return model(**address, **{name: columns[name].to_python(value)
                               for name, value in (data or {}).items() if name in columns})


def keep_version(app_id: str, item, *, user=None):
    """GARDE l'état présent de `item` comme une VERSION — le choix explicite de l'utilisateur, avant une
    relance ou à tout moment (Fabien, 2026-12-03). Le contenu rejoint la révision qui l'a produit : ses
    réglages et ses modèles sont ceux de cet état, même si l'utilisateur vient de les changer pour la
    relance. Un état retouché depuis sans trace reçoit la sienne. Rend la révision.

    Contrairement à la trace d'un passage, un échec SE DIT (`ValueError`) : la relance qui suit efface. La
    card est relue SOUS LE VERROU qu'un lancement prend aussi (`begin_processing`) : elle ne peut pas se
    mettre à réécrire ses fichiers pendant qu'on les pointe. Rien n'est copié (`_point_outputs`)."""
    from wama.common.services import card_history, process_runs, setting_tracks
    from wama.common.utils.port_fields import input_rows
    try:
        with _alone(item):
            present = type(item)._base_manager.get(pk=item.pk)
            if getattr(present, 'status', None) in process_runs.OPEN_STATES:
                raise ValueError("Cette card est en cours de traitement : son résultat est en train de changer.")
            names = _result_names(app_id, present)
            fields = result_fields(app_id, present, names)
            if not fields:
                raise ValueError("Cette card n'a pas encore de résultat à garder.")
            files = [name for name in fields if _carries_files(present, name)]
            if files and not hasattr(present, KEPT_FIELD):
                raise ValueError("Cette application ne garde pas encore les fichiers de ses versions.")
            references = [dict(ref, sha256=ref['sha256'] or _whole_sha(ref['path']))
                          for ref in output_references(present, fields)]
            revision = _result_revision(app_id, present, references)
            # Ce qui a fait ce résultat, quand la card a changé de fichier depuis (`note_source`).
            made = _made_from(current_revision(app_id, present))
            if revision is None:
                last = current_revision(app_id, present)
                # Une card sans aucune trace (d'avant les révisions) n'a pas été relancée depuis : ses
                # réglages d'aujourd'hui sont ceux qui l'ont produite (`backfill_prior_runs`, même règle).
                revision = record_revision(app_id, present, user=user, output_fields=fields,
                                           origin='process' if last is None else 'manual',
                                           settings=None if last is None else last.settings)
                if revision is None:
                    raise ValueError("La version n'a pas pu être enregistrée.")
            if made and revision.kept:      # déjà gardé, entier, avant que la card change de fichier
                if getattr(item, VERSIONS_FIELD, None) is False:
                    set_versions(app_id, item, True)
                return revision
            before = {name for number, name in _kept_contents(app_id, present) if number == revision.number}
            _point_outputs(present, revision, [ref for ref in references if ref['field'] in files])
            linked = _point_linked(app_id, present, revision, files)
            noted = share_values(app_id, present, keep_values(references, result_values(present, fields),
                                                              limit=None), before=revision.number)
            held = {ref.get('field') for ref in revision.outputs or [] if _holds_value(ref)}
            revision.outputs = ([ref for ref in revision.outputs or []
                                 if ref.get('field') in held or ref.get('field') not in fields]
                                + [ref for ref in noted if ref['field'] not in held])
            address = process_runs.address(present)
            tracks = made.get('tracks', setting_tracks.tracks_of(present))
            bases = made.get('track_bases', setting_tracks.bases_of(present))
            held_before = revision.kept or {}
            revision.kept = {
                'contents': fields,
                'files': made.get('files', _files_now(app_id, present)),
                **{key: held_before[key] for key in ('reference', 'origins') if key in held_before},
                # Ce que CE geste a gardé : supprimer la version ne retire rien à une correction.
                'fields': sorted({*(name for name in fields if name not in before), *linked,
                                  *((revision.kept or {}).get('fields') or ())}),
                'facts': made.get('facts') or _facts(app_id, present, names),
                'runs': [_row_data(row, address) for row in process_runs.lines(present)],
                'inputs': made.get('inputs', [_row_data(row, address) for row in input_rows(present)]),
                # Les RÉGLAGES DANS LE TEMPS de cet état (`services/setting_tracks`) : vus avec la
                # version, rendus à sa reprise — comme ses réglages.
                'tracks': tracks,
                # …et leurs BASES : l'historique que la version emporte s'y rejoue à sa reprise
                # (`card_history.keep`, étape 4 de `WAMA_COLLABORATION §7.0bis`).
                'track_bases': {name: base for name, base in bases.items() if name in tracks},
                'linked': {rel.name: [_row_data(row, ()) for row in getattr(present, rel.get_accessor_name()).all()]
                           for rel in linked_rows(type(present))},
            }
            revision.save(update_fields=['outputs', 'kept'])
            if made and hasattr(present, KEPT_FIELD):
                _hold_source(present, revision, made.get('reference') or '', made.get('origins'))
            # Une version porte l'historique de ses modifications (`card.version.historique`).
            # Les gestes des seules pistes qu'elle garde : une piste coupée ne revient pas avec elle.
            card_history.keep(present, revision.number, settings=set(tracks))
    except OSError as failed:
        raise ValueError("Les fichiers de cette version n'ont pas pu être gardés "
                         f"({failed.strerror or failed}).") from failed
    if hasattr(item, KEPT_FIELD):
        setattr(item, KEPT_FIELD, _kept_entries(item))
    apply_limit(app_id, item)
    # Garder une version est un geste de versions : il les ACTIVE quand on les avait désactivées
    # (l'assistant peut garder sans passer par le menu, qui n'offre « Garder » qu'activées).
    if getattr(item, VERSIONS_FIELD, None) is False:
        set_versions(app_id, item, True)
    return revision


def keep_versions(app_id: str, items, *, user=None) -> dict:
    """`keep_version` pour chacune de `items` (les cards d'un lot) : `{kept: {pk: numéro}, left: {pk: raison}}`.
    Une card sans résultat n'empêche pas les autres."""
    kept, left = {}, {}
    for item in items:
        try:
            kept[item.pk] = keep_version(app_id, item, user=user).number
        except ValueError as refused:
            left[item.pk] = str(refused)
    return {'kept': kept, 'left': left}


# ── Valeurs gardées : la version d'un champ de DONNÉE (2026-11-16) ──────────────────────
# Une VERSION gardée copie ses fichiers à côté d'eux (`keep_files`). Un champ de DONNÉE (la couche
# de corrections des détections) n'a pas de fichier : sa valeur se garde DANS la référence de la
# révision, à côté de son empreinte. Même conservation que les fichiers (la limite du compte), sans
# déclaration d'app : rien n'est copié sur le disque. ⚠ Depuis le 2026-12-13, un ENREGISTREMENT de
# page n'écrit plus de révision : c'est un geste de l'historique de la card (`card_history`) ; seule
# une version que l'on GARDE passe ici.

#: Au-delà, la valeur n'est pas gardée (la révision reste, avec son empreinte) — la borne d'un
#: texte édité (`surfaces.MAX_TEXT_CHARS`).
MAX_KEPT_VALUE_CHARS = 2_000_000
VALUE_KEY = 'value'
#: Le numéro de la révision qui PORTE la valeur, quand elle n'a pas changé depuis : la donnée n'est
#: écrite qu'une fois. Il désigne toujours le porteur, jamais un autre renvoi.
VALUE_FROM = 'value_from'


def keep_values(references: list, values, limit=MAX_KEPT_VALUE_CHARS) -> list:
    """Les références de sortie, celles des champs de `values` portant leur VALEUR (`VALUE_KEY`).
    Une valeur trop lourde (`limit` ; None : une version que l'utilisateur a demandée se garde entière)
    ou qui ne se sérialise pas n'est pas gardée — la référence le reste."""
    if not values:
        return references
    out = []
    for ref in references:
        name = ref.get('field')
        if name in values and not ref.get('path'):
            safe = json_safe(values[name])
            try:
                if limit is None or len(json.dumps(safe)) <= limit:
                    ref = dict(ref, **{VALUE_KEY: safe})
            except (TypeError, ValueError):
                pass
        out.append(ref)
    return out


def share_values(app_id: str, item, references: list, before=None) -> list:
    """Les références, une valeur INCHANGÉE remplacée par un renvoi (`VALUE_FROM`) à la révision qui
    la porte : même champ, même empreinte que la dernière révision qui GARDE ce champ. `before` : seules
    les révisions d'avant celle-ci comptent (garder une version rejoint une révision existante). Une liste
    de FICHIERS garde toujours la sienne : ses chemins s'apparient aux copies de SA révision (`item_at`)."""
    wanted = {ref['field'] for ref in references if VALUE_KEY in ref and not _carries_files(item, ref['field'])}
    if not wanted:
        return references
    last, earlier = {}, revisions_of(app_id, item)
    if before is not None:
        earlier = earlier.filter(number__lt=before)
    for number, outputs in earlier.values_list('number', 'outputs').iterator(chunk_size=1):
        for ref in outputs or []:
            if ref.get('field') in wanted and ref['field'] not in last and _holds_value(ref):
                holder = number if VALUE_KEY in ref else ref.get(VALUE_FROM)
                last[ref['field']] = (ref.get('sha256'), holder)
        if wanted <= set(last):
            break
    out = []
    for ref in references:
        sha, holder = last.get(ref.get('field'), (None, None))
        if VALUE_KEY in ref and ref['field'] in wanted and holder and sha == ref.get('sha256'):
            ref = {**{k: v for k, v in ref.items() if k != VALUE_KEY}, VALUE_FROM: holder}
        out.append(ref)
    return out


def kept_value(app_id: str, item, number: int, field: str) -> tuple:
    """`(gardée, valeur)` du champ de donnée `field` à la révision `number` — `(False, None)`
    quand la révision n'a pas modifié ce champ, ou que sa valeur n'est plus gardée."""
    revision = revisions_of(app_id, item).filter(number=number).first()
    for ref in (revision.outputs if revision is not None else None) or []:
        if ref.get('field') != field:
            continue
        if VALUE_KEY in ref:
            return True, ref[VALUE_KEY]
        if ref.get(VALUE_FROM) and ref[VALUE_FROM] != number:
            return kept_value(app_id, item, ref[VALUE_FROM], field)
    return False, None


def keeps_value(revision, field: str) -> bool:
    """La révision garde-t-elle la valeur du champ de donnée `field` (chez elle, ou par renvoi) ?"""
    return any(ref.get('field') == field and (VALUE_KEY in ref or ref.get(VALUE_FROM))
               for ref in revision.outputs or [])


def _counted(app_id: str, item, keep: int) -> set:
    """Les révisions dont le contenu reste sous une limite de `keep` : les `keep` dernières VERSIONS, les
    `keep` dernières corrections de la page d'édition (elles ne poussent pas les versions dehors) et les
    publiées."""
    versions = version_numbers(app_id, item)
    edits = {number for number, _field in _kept_contents(app_id, item)} - versions
    return ({*sorted(versions, reverse=True)[:keep], *sorted(edits, reverse=True)[:keep]}
            | set(revisions_of(app_id, item).filter(published_at__isnull=False)
                  .values_list('number', flat=True)))


def _latest(held) -> set:
    """Parmi `held` (`(numéro, champ)`), le contenu le plus récent de chaque champ : il ne part jamais."""
    last = {}
    for number, field in held:
        last[field] = max(number, last.get(field, 0))
    return {(number, field) for field, number in last.items()}


def _beyond(app_id: str, item, keep: int, held) -> set:
    """Ce qui part de `held` sous une limite de `keep`."""
    counted = _counted(app_id, item, keep)
    return {(number, field) for number, field in held if number not in counted} - _latest(held)


def _holds_value(ref) -> bool:
    return VALUE_KEY in ref or bool(ref.get(VALUE_FROM))


def prune_values(app_id: str, item, keep: int = 0) -> int:
    """Ne garde que les VALEURS que la limite compte (`_counted`) ; au-delà la valeur part, la révision
    reste et le dit (`purged`), comme un fichier purgé. `keep` à 0 : sans
    limite, rien ne part. Une valeur qu'une version GARDÉE désigne (`VALUE_FROM`) passe chez elle avant
    que son porteur ne s'allège. Rend le nombre de révisions allégées."""
    if not keep:
        return 0
    return _drop_values(app_id, item, _beyond(app_id, item, keep, _held_values(app_id, item)))


def _held_values(app_id: str, item) -> set:
    """`{(numéro, champ)}` des valeurs que les révisions gardent, chez elles ou par renvoi."""
    return {(number, ref.get('field'))
            for number, outputs in revisions_of(app_id, item).values_list('number', 'outputs')
            for ref in outputs or [] if _holds_value(ref)}


def _drop_values(app_id: str, item, gone: set) -> int:
    """Retire les valeurs `gone` ; une valeur qu'une version GARDÉE désigne passe d'abord chez elle.
    Rend le nombre de révisions allégées."""
    if not gone:
        return 0
    with _alone(item):
        revisions = list(revisions_of(app_id, item).order_by('number'))
        moving = {(r.number, ref.get('field')): ref[VALUE_KEY] for r in revisions
                  for ref in r.outputs or [] if VALUE_KEY in ref and (r.number, ref.get('field')) in gone}
        heirs, lightened = {}, 0
        for revision in revisions:
            outputs, changed, light = [], False, False
            for ref in revision.outputs or []:
                field, origin = ref.get('field'), (ref.get(VALUE_FROM), ref.get('field'))
                if (revision.number, field) in gone and _holds_value(ref):
                    ref = dict({k: v for k, v in ref.items() if k not in (VALUE_KEY, VALUE_FROM)}, purged=True)
                    changed = light = True
                elif origin in heirs:
                    ref, changed = dict(ref, **{VALUE_FROM: heirs[origin]}), True
                elif origin in moving:
                    heirs[origin] = revision.number
                    ref = {**{k: v for k, v in ref.items() if k != VALUE_FROM}, VALUE_KEY: moving[origin]}
                    changed = True
                outputs.append(ref)
            if changed:
                revision.outputs = outputs
                revision.save(update_fields=['outputs'])
            lightened += light
    return lightened


def kept_versions_limit(owner) -> int:
    """La limite de versions gardées qui s'applique aux cards de `owner` (0 : sans limite) — celle
    qu'`apply_limit` applique. Le geste d'un lot répété la lit pour ne pas proposer plus de passages
    gardés qu'elle n'en laisse (`ROUTE §10.6` 4.5, marche 5)."""
    from wama.accounts.limits import KEPT_VERSIONS, by_user
    return by_user(KEPT_VERSIONS, only=owner).get(owner.pk, 0) if owner is not None else 0


#: Les limites retenues par `limits_after`, `{(app, pk): (app, card)}` ; None hors d'un tel bloc.
_HELD_LIMITS = ContextVar('held_version_limits', default=None)


@contextmanager
def limits_after():
    """Les limites demandées dans ce bloc s'appliquent à sa SORTIE, jamais s'il échoue : élaguer efface des fichiers, qu'une
    transaction annulée ne rend pas. À ouvrir AUTOUR de la transaction. Rend les limites retenues : en ôter une l'épargne."""
    held = {}
    token = _HELD_LIMITS.set(held)
    try:
        yield held
    finally:
        _HELD_LIMITS.reset(token)
    for app_id, item in held.values():
        apply_limit(app_id, item)


def apply_limit(app_id: str, item) -> None:
    """Applique à `item` la limite de versions de son PROPRIÉTAIRE (`accounts.limits`) — son choix
    et celle qu'un administrateur lui impose. 0 : sans limite, rien ne part. Best-effort."""
    held = _HELD_LIMITS.get()
    if held is not None:
        held[app_id, item.pk] = (app_id, item)
        return
    try:
        keep = kept_versions_limit(getattr(item, 'user', None))
        if keep:
            over = version_numbers(app_id, item) - _counted(app_id, item, keep)
            prune_kept(app_id, item, keep)
            prune_values(app_id, item, keep)
            # Une version sans son contenu n'en est plus une — ni son historique.
            revisions_of(app_id, item).filter(number__in=over).update(kept=None)
            from wama.common.services import card_history
            for number in over:
                card_history.forget(item, version=number)
    except Exception as exc:
        logger.warning("[revisions] limite de versions non appliquée à %s (%s: %s)",
                       _target(app_id, item), type(exc).__name__, exc)


def forget(item) -> int:
    """Une card supprimée emporte ses VERSIONS (2026-12-02) : elles portent le contenu de ses
    résultats, qui ne doit pas lui survivre. Sa mesure de qualité, rangée à part
    (`ResultEvaluation`), continue de compter pour son modèle. Rend le nombre de lignes retirées."""
    from wama.common.models import ItemRevision
    from wama.common.utils.detail_registry import DetailRegistry
    apps = {item._meta.app_label, DetailRegistry.surface_or_label(type(item))}
    return ItemRevision.objects.filter(app__in=apps, object_type=type(item).__name__,
                                       object_id=item.pk).delete()[0]


# ── Fichiers gardés (reste 2 de §7.2) ───────────────────────────────────────────────────

#: Le champ de la card qui porte les fichiers gardés (`common.models.KeptOutputsMixin`).
KEPT_FIELD = 'kept_outputs'
#: Sous-dossier, à côté du fichier vivant, où vivent ses copies de révision.
KEPT_FOLDER = 'revisions'

#: `{app: champs dont la copie se garde, ou None = tous}` — rempli par `keep_outputs`, appelé
#: depuis le `ready()` de l'app qui le déclare (`processing.revisions` du manifeste) : ce module ne
#: nomme aucune app. UNE déclaration, un dictionnaire (2026-10-15) : deux tables se seraient
#: désaccordées à la première restauration. COMBIEN de versions se gardent n'est pas l'affaire de
#: l'app : c'est une limite du COMPTE (2026-12-02, décision de Fabien ; `apply_limit`).
_KEEPING = {}


def keep_outputs(app_id: str, fields=None, *, keep=None) -> None:
    """Déclare que `app_id` garde la copie de ses sorties SANS QU'ON LE DEMANDE : celle du dernier état
    produit (`working`, `keep_files`) et celle de chaque correction à la main de sa page d'édition. Les
    versions que l'utilisateur garde, elles, n'ont besoin d'aucune déclaration (`keep_version`).

    `fields` (2026-10-15, le composer) : les seules sorties concernées, celles qui s'éditent. Une trace du
    rendu copierait sinon l'audio entier (≈ 100 Mo) à chaque passe. Sans `fields`, toutes — la règle du
    Writer, dont les sorties sont des textes.

    `keep` est SANS EFFET : une jumelle générée avant le 2026-12-02 (ou ramenée en arrière) le
    passe encore, et une copie figée ne doit pas empêcher WAMA de démarrer."""
    _KEEPING[app_id] = tuple(fields) if fields else None


def keeps_outputs(app_id: str) -> bool:
    """`app_id` garde-t-il les fichiers de ses révisions ?"""
    return app_id in _KEEPING


def kept_declaration(app_id: str):
    """La déclaration de `app_id` telle que le manifeste la porte (`processing.revisions`) : `{}`
    quand il garde toutes ses sorties, `'fields'` quand seules certaines se gardent ; None s'il ne
    garde rien. Lue par l'extraction (2026-11-01) : sans elle, la jumelle d'une app qui garde ses
    versions (le composer) naissait avec le champ mais sans la déclaration à la rétention."""
    if not keeps_outputs(app_id):
        return None
    return {'fields': list(_KEEPING[app_id])} if _KEEPING[app_id] else {}


def keeps_field(app_id: str, field: str) -> bool:
    """La copie de la sortie `field` se garde-t-elle pour `app_id` ?"""
    if not keeps_outputs(app_id):
        return False
    fields = _KEEPING[app_id]
    return fields is None or field in fields


#: `{app: {champ: {files, restored}}}` — les sorties qui en DÉSIGNENT d'autres (`link_files`).
_LINKED = {}


def link_files(app_id: str, field: str, *, files: str, restored: str = '') -> None:
    """Déclare que la sortie `field` de `app_id` nomme des fichiers qui vivent AILLEURS que dans son résultat :
    l'index des pistes séparées, chacune l'entrée d'une card dérivée (2026-12-04). Une version les POINTE, sans
    les recopier : la relance ne les efface pas et n'écrit pas par-dessus (`points_at`, lu par
    `ctx.output_place`).

    Deux fonctions nommées par leur chemin : `files(card)` rend ces chemins (relatifs à MEDIA_ROOT),
    `restored(card)` rend à leurs porteurs ceux d'une version qu'on reprend."""
    _LINKED.setdefault(app_id, {})[field] = {'files': files, 'restored': restored}


def linked_declaration(app_id: str) -> dict:
    """Les sorties qui en désignent d'autres, telles que le manifeste les porte (`processing.linked_files`)."""
    return {field: {role: path for role, path in declared.items() if path}
            for field, declared in _LINKED.get(app_id, {}).items()}


def _linked(app_id: str, role: str) -> dict:
    """`{champ: fonction}` déclarées sous `role` (`files` ou `restored`)."""
    from django.utils.module_loading import import_string
    return {field: import_string(declared[role]) for field, declared in _LINKED.get(app_id, {}).items()
            if declared[role]}


def points_at(item, rel: str) -> bool:
    """Une version de `item` désigne-t-elle le fichier `rel` lui-même, et non une copie ?"""
    return hasattr(item, KEPT_FIELD) and any(e.get('path') == rel for e in _kept_entries(item))


def _point_linked(app_id: str, item, revision, fields) -> set:
    """Pointe, pour `revision`, les fichiers que désignent les sorties `fields` ; rend les clés d'entrée
    (`<champ>/files`), que la suppression de la version retire comme les autres."""
    pointed = [{'path': rel, 'field': f'{field}/files', 'revision': revision.number, 'sha256': ''}
               for field, files in _linked(app_id, 'files').items() if field in fields for rel in files(item)]
    keys = {entry['field'] for entry in pointed}
    if keys:
        _write_entries(item, [e for e in _kept_entries(item) if e.get('revision') != revision.number
                              or e.get('field') not in keys] + pointed)
    return keys


def kept_path(path: str, number: int) -> str:
    """Où vivait la copie de `path` pour la révision `number`, jusqu'au 2026-12-21 (une version POINTE
    désormais son fichier, `_point_outputs`) : à côté de lui, dans `revisions/`, numérotée —
    `…/drafts/7_draft.md` → `…/drafts/revisions/7_draft.r3.md`. Gardé pour nommer ces copies-là, que
    `original_path` relit (relevé du 2026-12-21 sur la base réelle : 49 copies, 0,4 Mo)."""
    import posixpath
    folder, name = posixpath.split(str(path).replace('\\', '/'))
    stem, ext = posixpath.splitext(name)
    return posixpath.join(folder, KEPT_FOLDER, f'{stem}.r{number}{ext}')


def _kept_entries(item) -> list:
    """La liste gardée telle qu'elle est EN BASE (l'instance de l'appelant peut être plus vieille
    qu'un enregistrement concurrent)."""
    value = (type(item).objects.filter(pk=item.pk).values_list(KEPT_FIELD, flat=True).first())
    return list(value or [])


def _carries_files(item, name: str) -> bool:
    """Le champ `name` de `item` désigne-t-il des fichiers : un champ fichier, ou une liste de chemins
    DÉCLARÉE (`file_references.path_list_fields` — les images d'une génération) ?"""
    from django.db.models import FileField

    from wama.common.utils.file_references import path_list_fields
    return (isinstance(type(item)._meta.get_field(name), FileField)
            or any(isinstance(item, model) and field == name for model, field in path_list_fields()))


def _listed(item, name: str) -> list:
    """Les chemins (relatifs à MEDIA_ROOT) des fichiers de la liste déclarée `name` ; [] si ce n'en est pas une."""
    from wama.common.utils.file_references import listed_paths
    return [rel for field, rel in listed_paths(item) if field == name]


def _whole_sha(path: str) -> str:
    """L'empreinte d'un fichier de MEDIA, quel que soit son poids : une version d'une longue vidéo inchangée
    se reconnaît elle aussi (`sha256_of` s'arrête à 512 Mo, pour ne pas ralentir chaque passage)."""
    import os

    from django.conf import settings

    from wama.common.utils.provenance import sha256_of
    return sha256_of(os.path.join(settings.MEDIA_ROOT, path), limite=float('inf')) if path else ''


def original_path(kept: str) -> str:
    """Le chemin dont `kept_path` a fait la copie : `…/drafts/revisions/7_draft.r3.md` → `…/drafts/7_draft.md`.
    Lu du nom, il suit une card transférée ou un dossier déplacé."""
    import posixpath
    import re
    folder, name = posixpath.split(str(kept).replace('\\', '/'))
    stem, ext = posixpath.splitext(name)
    return posixpath.join(posixpath.dirname(folder), re.sub(r'\.r\d+$', '', stem) + ext)


def _point_outputs(item, revision, references: list, *, working=False) -> list:
    """Garde dans la liste de `item` les fichiers que nomment `references`, pour `revision` : l'entrée POINTE
    le fichier lui-même, rien n'est copié (règle de Fabien du 2026-12-21 : *un fichier n'est jamais copié ;
    un fichier de sortie est un nouveau fichier, pointé quand on le garde*). Le passage suivant ne l'écrase
    pas : le squelette le met de côté avant d'écrire (`queue_duplication.set_aside_shared`), l'éditeur écrit
    à côté d'un fichier pointé (`surface_views._write_text`), et ses liens le suivent (`repoint`).
    Un contenu que la card garde DÉJÀ (même champ, même empreinte) est pointé là où il est. Une entrée :
    `{path, field, revision, sha256, source}` — `source`, le chemin du résultat au moment où on l'a gardé
    (une liste de la version le nomme ainsi ; la reprise y rend ses lignes de process) — plus `working`
    (l'état produit par le dernier passage, pas une version). Les copies d'avant le 2026-12-21
    (`kept_path`) restent lues telles quelles. Rend les entrées ajoutées."""
    import os

    from django.conf import settings
    entries = _kept_entries(item)
    added = []
    for ref in references:
        field, path = ref.get('field') or '', ref.get('path') or ''
        for rel_source in [path] if path else _listed(item, field):
            if not os.path.isfile(os.path.join(settings.MEDIA_ROOT, rel_source)):
                continue
            sha = ref.get('sha256') or '' if path else _whole_sha(rel_source)
            rel = next((e['path'] for e in reversed(entries + added)
                        if sha and e.get('field') == field and e.get('sha256') == sha and e.get('path')
                        and os.path.isfile(os.path.join(settings.MEDIA_ROOT, e['path']))), '') or rel_source
            entry = {'path': rel, 'field': field, 'revision': revision.number, 'sha256': sha,
                     'source': rel_source}
            if working:
                entry['working'] = True
            added.append(entry)
    if added:
        # Une même révision ne garde un champ qu'une fois : sa copie de travail devient la version.
        fields = {entry['field'] for entry in added}
        entries = [e for e in entries
                   if e.get('revision') != revision.number or e.get('field') not in fields] + added
        _write_entries(item, entries)
    return added


def _write_entries(item, entries: list) -> None:
    type(item).objects.filter(pk=item.pk).update(**{KEPT_FIELD: entries})
    setattr(item, KEPT_FIELD, entries)


def keep_files(app_id: str, item, revision, *, working=False) -> list:
    """Garde les fichiers de sortie de `revision` que l'app DÉCLARE (`keep_outputs`) : une correction à la
    main est une version ; un passage (`working`) ne garde que sa COPIE DE TRAVAIL, qui remplace celle du
    passage d'avant. Rend les entrées ajoutées. Rien pour une app qui ne déclare rien ou un fichier absent.
    Best-effort : ne lève jamais — une copie manquée laisse la révision désigner le fichier vivant."""
    if not keeps_outputs(app_id) or not hasattr(item, KEPT_FIELD):
        return []
    try:
        added = _point_outputs(item, revision, [ref for ref in revision.outputs or [] if ref.get('path')
                                               and keeps_field(app_id, ref.get('field') or '')],
                              working=working)
        if working and added:
            stay = _latest({(e.get('revision'), e.get('field')) for e in _kept_entries(item)})
            _drop_files(app_id, item, {(e.get('revision'), e.get('field')) for e in _kept_entries(item)
                                       if e.get('working')} - stay, say=False)
        return added
    except Exception as exc:
        logger.warning("[revisions] fichiers de la révision %s non gardés (%s: %s)",
                       getattr(revision, 'number', '?'), type(exc).__name__, exc)
        return []


def prune_kept(app_id: str, item, keep: int = 0) -> list:
    """Ne garde que les fichiers que la limite compte (`_counted` ; 0 : tous).
    Au-delà, le fichier part — s'il vit chez l'app de la card, qu'aucune version gardée ne le pointe et
    que rien d'autre ne le désigne, les règles de `safe_delete_file` — et la révision le dit (`purged`
    sur sa référence, §7.1 « fichier purgé ») ; elle-même n'est jamais effacée. Rend les chemins
    retirés."""
    if not keep or not hasattr(item, KEPT_FIELD):
        return []
    held = {(e.get('revision'), e.get('field')) for e in _kept_entries(item)}
    working = {(e.get('revision'), e.get('field')) for e in _kept_entries(item) if e.get('working')}
    # Les fichiers d'entrée d'une version partent avec elle : « le plus récent reste » ne vaut que pour un résultat.
    sources = {(number, field) for number, field in held if _is_source(field)}
    counted = _counted(app_id, item, keep) if sources else ()
    return _drop_files(app_id, item, (_beyond(app_id, item, keep, held - sources) - working)
                       | {one for one in sources if one[0] not in counted})


def _is_source(field) -> bool:
    return str(field or '').endswith(SOURCE_SUFFIX)


def _drop_files(app_id: str, item, dropped: set, *, say=True) -> list:
    """Retire de la liste les copies `dropped` (`{(numéro, champ)}`) et efface celles que plus rien ne
    pointe ; `say` : la révision dit que son contenu est parti (pas pour une copie de travail remplacée,
    que personne n'avait gardée). Rend les chemins effacés."""
    if not dropped:
        return []
    with _alone(item):
        stay, gone = [], []
        for entry in _kept_entries(item):
            (gone if (entry.get('revision'), entry.get('field')) in dropped else stay).append(entry)
        if not gone:
            return []
        _write_entries(item, stay)
        by_number = {}
        for entry in gone if say else ():
            by_number.setdefault(entry.get('revision'), set()).add(entry.get('field'))
        for revision in revisions_of(app_id, item).filter(number__in=list(by_number)):
            fields = by_number[revision.number]
            revision.outputs = [dict(ref, purged=True) if ref.get('field') in fields else ref
                                for ref in revision.outputs or []]
            revision.save(update_fields=['outputs'])
    # Les fichiers APRÈS la base : la liste ne les nomme plus, aucune version ne peut plus les pointer.
    still_pointed = {entry.get('path') for entry in stay}
    given = {entry.get('path') for entry in gone if _is_source(entry.get('field'))}
    for rel in given - still_pointed:            # un fichier que la personne a DONNÉ se libère, il ne s'efface pas
        from wama.common.utils.queue_duplication import release_held_file
        release_held_file(item, rel, holder=item, holder_field=KEPT_FIELD, origin='version')
    return [rel for rel in dict.fromkeys(entry.get('path') or '' for entry in gone)
            if rel not in still_pointed and rel not in given and _discard(item, rel, KEPT_FIELD)]


def _discard(item, rel: str, field: str) -> bool:
    """Efface un fichier que la card vient de cesser de désigner par `field` : chez elle seulement, et si
    rien d'autre ne le désigne — les règles de `safe_delete_file`, ses fichiers dérivés compris."""
    import os

    from django.conf import settings

    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.queue_duplication import owns_file, release_held_file
    from wama.common.utils.video_compat import drop_playback_copy
    if rel and not owns_file(item, rel):          # celui d'une originale partie : libéré pour son propriétaire
        release_held_file(item, rel, holder=item, holder_field=field, origin=field)
        return False
    if not rel or is_referenced_elsewhere(
            rel, label=item._meta.label, pk=item.pk, field=field):
        return False
    try:
        os.remove(os.path.join(settings.MEDIA_ROOT, rel))
    except OSError:
        return False
    drop_playback_copy(rel)
    return True


def kept_file(app_id: str, item, number: int, field: str) -> str:
    """Le fichier GARDÉ du champ `field` à la révision `number` (chemin relatif à MEDIA_ROOT), ''
    s'il n'y en a pas (révision sans ce champ, fichier purgé, app qui ne garde pas)."""
    return next((entry.get('path') or '' for entry in _entries_of(item, number, field)), '')


def _entries_of(item, number: int, field: str) -> list:
    return [entry for entry in getattr(item, KEPT_FIELD, None) or []
            if entry.get('revision') == number and entry.get('field') == field]


# ── Lecture ────────────────────────────────────────────────────────────────────────────

def revisions_of(app_id: str, item):
    """Toutes les révisions de `item`, la plus récente d'abord."""
    from wama.common.models import ItemRevision
    return ItemRevision.objects.filter(**_target(app_id, item)).order_by('-number')


def current_revision(app_id: str, item):
    """La dernière révision de `item`, ou None s'il n'a encore rien produit."""
    return revisions_of(app_id, item).first()


def current_revisions(app_id: str, items, *, only=()) -> list:
    """La dernière révision de chacune des cards `items` (d'un même modèle), avec le fait du journal
    auquel elle se rattache (`outcome`) — `current_revision` pour toutes en UNE requête. Une card qui
    n'a encore rien produit n'y figure pas. `only` : les seules colonnes à lire (une révision porte
    ses sorties, ses réglages et ce qu'elle garde ; un lecteur qui n'en veut que le fait les laisse)."""
    from wama.common.models import ItemRevision
    from wama.common.utils.app_modes import surface_app
    items = [item for item in items if getattr(item, 'pk', None) is not None]
    if not items:
        return []
    rows = (ItemRevision.objects
            .filter(app=surface_app(app_id or ''), object_type=type(items[0]).__name__,
                    object_id__in=[item.pk for item in items])
            .order_by('object_id', '-number').distinct('object_id').select_related('outcome'))
    if only:
        rows = rows.only('object_id', 'number', 'outcome', *only)
    return list(rows)


def published_revision(app_id: str, item):
    """La dernière révision PUBLIÉE — celle qu'un hébergement montre. None si aucune."""
    return (revisions_of(app_id, item).filter(published_at__isnull=False)
            .order_by('-published_at', '-number').first())


def _kept_contents(app_id: str, item) -> set:
    """`{(numéro, champ)}` de tout contenu gardé — par une version ou par une correction —, copies de travail
    exclues."""
    entries = _kept_entries(item) if hasattr(item, KEPT_FIELD) else []
    return _held_values(app_id, item) | {
        (e.get('revision'), e.get('field')) for e in entries if not e.get('working')}


def version_numbers(app_id: str, item) -> set:
    """Les numéros des VERSIONS de `item` : les révisions que l'utilisateur a gardées."""
    return set(revisions_of(app_id, item).filter(kept__isnull=False).values_list('number', flat=True))


#: Le champ de la card qui dit si ses versions sont activées (`KeptOutputsMixin.versions_enabled`).
VERSIONS_FIELD = 'versions_enabled'


def carries_versions(model) -> bool:
    """Les cards de `model` portent-elles l'interrupteur de versions (`KeptOutputsMixin`) ?"""
    return any(f.name == VERSIONS_FIELD for f in model._meta.concrete_fields)


def versions_on(app_id: str, item) -> bool:
    """Les versions de la card sont-elles ACTIVÉES (`WAMA_COLLABORATION §7.0bis`, décision 3, forme du
    2026-12-13) ? Son réglage quand il est posé ; jamais posé, elle suit ce qu'elle a (activées si elle
    garde déjà des versions — une card d'avant l'interrupteur ne les perd pas de vue). Une card qui ne
    porte pas le champ n'a pas de versions."""
    if not hasattr(item, VERSIONS_FIELD):
        return False
    held = getattr(item, VERSIONS_FIELD)
    return bool(version_numbers(app_id, item)) if held is None else bool(held)


def versions_on_ids(app_id: str, items) -> set:
    """Les identifiants (texte) des cards de `items` dont les versions sont activées — UNE requête pour
    celles qui n'ont jamais réglé l'interrupteur (le menu de card les lit par file)."""
    from wama.common.models import ItemRevision
    from wama.common.utils.app_modes import surface_app
    items = [i for i in items if getattr(i, 'pk', None) is not None and hasattr(i, VERSIONS_FIELD)]
    on = {str(i.pk) for i in items if getattr(i, VERSIONS_FIELD) is True}
    unset = [i for i in items if getattr(i, VERSIONS_FIELD) is None]
    if unset:
        held = set(ItemRevision.objects.filter(
            app=surface_app(app_id or ''), object_type=type(unset[0]).__name__,
            object_id__in=[i.pk for i in unset],
            kept__isnull=False).values_list('object_id', flat=True))
        on |= {str(i.pk) for i in unset if i.pk in held}
    return on


def set_versions(app_id: str, item, on: bool, *, by: str = 'user') -> dict:
    """ACTIVE ou DÉSACTIVE les versions de la card — par un geste (`by='user'` : « Versions ▸ Activer »,
    l'assistant) ou par une CONTRAINTE (`by='constraint'` : un lot répété qui garde chaque passage).
    Désactiver n'efface AUCUNE version : on cesse de les montrer et d'en garder ; un passage d'un lot
    répété qui viendrait ensuite n'en garde plus (il lit `versions_on`). Rend `{on, changed, kept,
    message}` ; lève `ValueError` pour une card qui ne porte pas de versions."""
    if not hasattr(item, VERSIONS_FIELD):
        raise ValueError("Cette card ne garde pas de versions.")
    was = versions_on(app_id, item)
    type(item).objects.filter(pk=item.pk).update(**{VERSIONS_FIELD: bool(on)})
    setattr(item, VERSIONS_FIELD, bool(on))
    kept = len(version_numbers(app_id, item))
    if on:
        message = ("Versions activées" + (" par le lot répété" if by == 'constraint' else '')
                   + " : chaque relance qui réécrit le résultat le garde d'abord comme version ; "
                     "le volet les montre.")
    else:
        message = ("Versions désactivées : plus aucune ne se garde ni ne se montre"
                   + (f" — les {kept} versions gardées restent, réactiver les rend." if kept else '.'))
    return {'on': bool(on), 'changed': was != bool(on), 'kept': kept, 'message': message}


def relaunch_rewrites(item, process: str = '', results=None) -> bool:
    """La relance de `item` RÉÉCRIT-elle un résultat (le DESTRUCTIF de la décision 8, déduit des
    sorties déclarées, `WAMA_COLLABORATION §7.0bis` (2) du 2026-12-09) ? Les process qu'elle joue
    sont ceux que le lanceur jouera (`AppPipeline.steps_to_run`, la décision que lit aussi
    `card_history.regenerated`) : la card entière rejoue ce qui n'est plus à jour et son aval, le ▶
    d'un process (`process`) rejoue lui et ses amonts périmés. Sans pipeline déclaré, toujours (une
    relance refait le résultat).
    Une étape jouée réécrit quand l'une de ses sorties DÉCLARÉES (`ProcessSpec.outputs`) porte un des
    résultats présents de la card (`results`, ceux que garderait la version — `result_fields`) ; une
    étape dont aucune sortie ne porte de résultat ne détruit rien (corrigé à la relecture du
    2026-12-21 : la première écriture ne lisait que « joue-t-elle une étape ? »).
    ⚠ Une étape qui ne déclare AUCUNE sortie est présumée réécrire : « non déclaré » n'est pas « n'écrit
    rien ». Mesuré le 2026-12-21 : describer, enhancer, imager et synthesizer ne déclarent aucune sortie,
    ni les étapes de texte du Transcriber — l'image que `generate` réécrit compris. Une version de trop
    ne perd rien (le même état ne se garde pas deux fois) ; une version manquante perd le résultat."""
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(item)
    if pipeline is None:
        return True
    try:
        run = pipeline.steps_to_run(item, pipeline.requested_model(item), only=process or None)
    except (KeyError, ValueError):
        return True                     # dans le doute, on garde : une version de trop ne perd rien
    kept = None if results is None else set(results)
    return any(not spec.outputs or kept is None or set(spec.outputs) & kept for spec in run)


def keep_before_relaunch(app_id: str, item, *, user=None, process: str = '') -> str:
    """Décision 3 du 2026-12-08 (`WAMA_COLLABORATION §7.0bis`) : versions ACTIVÉES, la relance d'un
    process destructif garde d'abord le résultat présent comme VERSION — rien n'est écrasé. Appelée
    par `process_control.begin_processing`, par où passe tout lancement (▶ d'une card, « Tout
    lancer », ▶ d'une étape, ▶ d'un lot, l'assistant), AVANT que la card passe en cours.
    Rien à faire (versions désactivées ou absentes, card en cours, aucun résultat, relance qui ne
    réécrit rien) : ''. Un état déjà gardé ne se garde pas deux fois (`keep_version` reprend sa
    révision). Rend le motif quand la version n'a pas pu être gardée : la relance ne part pas et le
    dit (§7.0, « une version non gardée arrête la relance »)."""
    from wama.common.services.process_runs import OPEN_STATES
    if not hasattr(item, VERSIONS_FIELD) or getattr(item, 'status', None) in OPEN_STATES:
        return ''
    if not versions_on(app_id, item):
        return ''
    results = result_fields(app_id, item, _result_names(app_id, item))
    if not results or not relaunch_rewrites(item, process, results):
        return ''
    try:
        keep_version(app_id, item, user=user)
    except ValueError as refused:
        return f"Le résultat présent n'a pas pu être gardé comme version, rien n'est relancé : {refused}"
    except Exception as failed:
        # Toute autre défaillance arrête aussi la relance, en le disant (relecture du 2026-12-21) : elle
        # sortait en erreur 500 et coupait « Tout lancer » et le ▶ d'un lot au milieu de leurs cards.
        logger.exception("version d'avant relance de %s #%s", app_id, getattr(item, 'pk', None))
        return f"Le résultat présent n'a pas pu être gardé comme version, rien n'est relancé : {failed}"
    return ''


def versions_of(app_id: str, item) -> list:
    """Les versions de `item`, la plus récente d'abord. Vide pour une card qui n'en a pas."""
    return list(revisions_of(app_id, item).filter(kept__isnull=False).select_related('user'))


def _version(app_id: str, item, number: int):
    revision = revisions_of(app_id, item).filter(number=number, kept__isnull=False).first()
    if revision is None:
        raise LookupError(f"La card n'a pas de version {number}.")
    return revision


def _on_disk(path) -> bool:
    import os

    from django.conf import settings
    return bool(path) and os.path.isfile(os.path.join(settings.MEDIA_ROOT, str(path)))


def _set_settings(item, settings) -> list:
    """Pose sur `item` les réglages `settings` d'une révision — colonnes et conteneur (`settings_snapshot`) ;
    rend les colonnes posées. Un fichier n'en est pas un : c'est une entrée."""
    from django.db.models import FileField
    columns, options, names = _columns(type(item)), {}, []
    for name, value in (settings or {}).items():
        if name not in columns:
            options[name] = value
        elif not columns[name].is_relation and not isinstance(columns[name], FileField):
            setattr(item, name, columns[name].to_python(value))
            names.append(name)
    if options and OPTIONS_CONTAINER in columns:
        setattr(item, OPTIONS_CONTAINER, {**(getattr(item, OPTIONS_CONTAINER, None) or {}), **options})
        names.append(OPTIONS_CONTAINER)
    return names


def item_at(app_id: str, item, number: int):
    """`item` tel qu'il était à la VERSION `number` : un élément à part, jamais enregistrable, portant le
    contenu, les réglages, la consigne, les entrées et les lignes de process de cette version. L'aperçu, le
    détail et la mesure communs le lisent comme ils lisent la card — une version n'a pas de rendu à elle.
    Lève `LookupError` pour ce qui n'en est pas une.

    Un champ de résultat que cette version ne portait pas est vide : jamais celui d'un autre passage. Un
    fichier d'entrée retiré du disque depuis l'est aussi : jamais celui d'une autre entrée."""
    import copy

    from django.db.models import FileField

    from wama.common.models import ElementInput, ProcessRun
    from wama.common.services.process_pipeline import PRELOADED, TRACKS_MEMO
    from wama.common.services.process_runs import address
    from wama.common.utils.file_references import relocated_list
    from wama.common.utils.output_formats import NATIVE_FIELD
    from wama.common.utils.port_fields import SHOWN_INPUTS
    revision = _version(app_id, item, number)
    shown = copy.copy(item)
    # Rien de ce que l'élément a retenu de son état PRÉSENT (valeurs calculées, process, coupe).
    columns = _columns(type(item))
    shown.__dict__ = {f.attname: item.__dict__[f.attname] for f in columns.values()
                      if f.attname in item.__dict__}
    shown._state = copy.copy(item._state)
    shown.save = shown.delete = _read_only
    shown.version_shown = revision
    at, kept = address(item), revision.kept
    # Les lignes des process et les entrées de la TABLE sont lues ici avant la base.
    setattr(shown, PRELOADED, [_row_from(ProcessRun, row, at) for row in kept.get('runs') or ()])
    setattr(shown, SHOWN_INPUTS, [_row_from(ElementInput, row, at) for row in kept.get('inputs') or ()
                                  if not row.get('file') or _on_disk(row['file'])])
    # Ses pistes de réglage, jamais celles d'aujourd'hui (une version d'avant les pistes n'en a pas).
    shown.__dict__[TRACKS_MEMO] = dict(kept.get('tracks') or {})
    shown._prefetched_objects_cache = {}
    for rel in linked_rows(type(item)):
        rows = rel.related_model._default_manager.all()
        rows._result_cache = [_row_from(rel.related_model, row, {rel.field.name: shown})
                              for row in (kept.get('linked') or {}).get(rel.name) or ()]
        shown._prefetched_objects_cache[rel.cache_name] = rows
    _set_settings(shown, revision.settings)
    for name, value in (kept.get('facts') or {}).items():
        if name in columns:
            if isinstance(columns[name], FileField):
                value = value if _on_disk(value) else ''
            setattr(shown, name, columns[name].to_python(value))
    if 'status' in columns:          # une version est l'état d'un succès, quoi que fasse la card depuis
        shown.status = 'SUCCESS'
    if 'reference' in kept:          # faite d'un autre fichier : elle se mesure contre la référence de CE fichier
        from wama.common.services.result_evaluation import evaluation_spec
        spec = evaluation_spec(app_id)
        if spec is not None:
            setattr(shown, spec.reference_field, kept['reference'] if _on_disk(kept['reference']) else '')
    if NATIVE_FIELD in columns:
        setattr(shown, NATIVE_FIELD, columns[NATIVE_FIELD].get_default())
    contents = set(kept.get('contents') or ())
    for name in dict.fromkeys([*_result_names(app_id, item), *contents]):
        if name not in columns:
            continue
        if isinstance(columns[name], FileField):
            setattr(shown, name, kept_file(app_id, item, number, name) if name in contents else '')
            continue
        held, value = kept_value(app_id, item, number, name) if name in contents else (False, None)
        if held and _carries_files(item, name):
            value = relocated_list(value, {entry['source']: entry['path']
                                           for entry in _entries_of(item, number, name) if entry.get('source')})
        setattr(shown, name, value if held else columns[name].get_default())
    return shown


def _read_only(*_args, **_kwargs):
    raise RuntimeError("Une version se regarde : elle ne s'enregistre pas et ne s'efface pas comme une card.")


def revision_rows(revisions) -> list:
    """Des révisions telles qu'on les LISTE — le volet d'une card, la page d'édition, l'assistant : numéro,
    date, origine, auteur, modèles employés sous leur nom du catalogue, publiée."""
    from wama.common.models import ItemRevision
    from wama.common.utils.card_chips import catalog_names
    revisions = list(revisions)
    labels = dict(ItemRevision.ORIGIN_CHOICES)
    names = catalog_names({key for revision in revisions for key in revision.model_keys or []})
    return [{'number': r.number,
             'created_at': r.created_at.isoformat(),
             'origin': r.origin,
             'origin_label': str(labels.get(r.origin, r.origin)),
             'user': (r.user.get_full_name() or r.user.username) if r.user else '',
             'models': [names.get(key) or key for key in r.model_keys or []],
             'published': r.published_at is not None} for r in revisions]


def version_rows(app_id: str, item) -> list:
    """Les versions de `item` (`revision_rows`), chacune disant si le résultat présent de la card est le
    sien (`current`), ce qui change depuis celle d'avant (`since`, `version_compare.changes_by_version`)
    combien de gestes son historique porte (`gestures`, `card_history.keep`), et le fichier qui l'a faite quand la
    card en porte un autre (`made_from`) : la reprendre le rend aussi."""
    # Une clé UUID (monde Lab) n'a pas de révision : elles s'adressent par un numéro.
    found = versions_of(app_id, item) if isinstance(item.pk, int) else []
    if not found:
        return []
    from wama.common.services.card_history import gestures_by_version
    from wama.common.services.version_compare import changes_by_version
    present, since = _present_shas(app_id, item), changes_by_version(app_id, item, found)
    gestures = gestures_by_version(item)
    return [dict(row, current=bool(present) and _shas_of(revision) == present,
                 since=since.get(revision.number), gestures=gestures.get(revision.number, 0),
                 made_from=other_file(app_id, item, revision))
            for revision, row in zip(found, revision_rows(found))]


def _shas_of(revision) -> dict:
    contents = set((revision.kept or {}).get('contents') or ())
    return {ref['field']: ref.get('sha256') or None for ref in revision.outputs or []
            if ref.get('field') in contents}


def _present_shas(app_id: str, item) -> dict:
    """`{champ: empreinte}` du résultat PRÉSENT d'une card réussie — celle d'un fichier est lue à la
    dernière révision qui l'a noté (la recalculer à chaque ouverture du volet le relirait entier), celle
    d'une valeur est recalculée : une retouche sans trace se voit. {} quand la card n'a pas de résultat."""
    if getattr(item, 'status', 'SUCCESS') != 'SUCCESS':
        return {}
    noted = _noted_shas(app_id, item)
    return {name: (noted.get(name) if _carries_files(item, name) else _value_fingerprint(item, name))
            for name in result_fields(app_id, item, _result_names(app_id, item))}


def delete_version(app_id: str, item, number: int) -> None:
    """Supprime la VERSION `number` : ce qu'elle gardait part, sauf ce qu'une autre pointe encore ; la trace
    du passage reste, comme ce qu'une correction de la page d'édition avait gardé. Lève `LookupError` si ce
    n'en est pas une."""
    revision = _version(app_id, item, number)
    gone = {(number, field) for field in revision.kept.get('fields') or ()}
    with _alone(item):
        # La publication montrait ce contenu : elle part avec lui.
        revisions_of(app_id, item).filter(number=number).update(
            kept=None, published_at=None, published_by=None)
        # …et l'historique qu'elle emportait.
        from wama.common.services import card_history
        card_history.forget(item, version=number)
        if hasattr(item, KEPT_FIELD):
            entries = _kept_entries(item)
            # La copie du dernier état produit redevient celle de TRAVAIL de l'app qui la déclare.
            last = _latest({(e.get('revision'), e.get('field')) for e in entries}) & gone
            back = {field for _number, field in last if keeps_field(app_id, field) and not _is_source(field)}
            if back:
                _write_entries(item, [dict(e, working=True) if e.get('revision') == number
                                      and e.get('field') in back else e for e in entries])
                gone -= {(number, field) for field in back}
    _drop_values(app_id, item, gone)
    if hasattr(item, KEPT_FIELD):
        _drop_files(app_id, item, gone)


def _restored_facts(item) -> set:
    """Les faits qu'une version REND à la card : ceux que son app déclare faire partie du résultat — ce dont
    une copie repart à zéro (`element_declaration`) —, sa consigne, la trace de celle-ci et le temps passé.
    Le titre, le classement, le partage et les fichiers d'entrée restent ceux de la card."""
    from wama.common.models import ProcessingTimeMixin, PromptScoped
    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.port_fields import instruction_fields
    declared = element_declaration(type(item)) or {}
    shared = {f.name for mixin in (PromptScoped, ProcessingTimeMixin) if isinstance(item, mixin)
              for f in mixin._meta.local_fields}
    return {*(declared.get('reset_on_duplicate') or {}), *instruction_fields(type(item)).values(),
            *shared} - RUN_FIELDS


def restore_version(app_id: str, item, number: int, *, user=None, keep_present: bool = False):
    """REPREND la version `number` : son contenu, ses réglages et sa consigne redeviennent ceux de la card,
    comme si ce passage venait d'avoir lieu — une révision de plus le trace, la version reste. Le résultat
    présent est remplacé, comme par une relance ; `keep_present` en fait d'abord une version.
    Faite d'un autre fichier que celui que la card porte aujourd'hui, la version rend aussi le SIEN et sa référence
    (2026-12-31) : un résultat ne se pose jamais sur un fichier dont il ne vient pas.

    La card POINTE de nouveau les fichiers de la version, là où ils sont : rien n'est recopié (règle du
    2026-12-21). Le passage suivant ne les réécrit pas — le squelette met de côté un fichier pointé avant
    d'écrire (`queue_duplication.set_aside_shared`), l'éditeur écrit à côté. Aucun fichier d'une autre card
    n'est touché. Lève `LookupError` (pas une version) ou `ValueError` (la raison)."""
    import copy

    from django.db.models import FileField

    from wama.common.models import ItemRevision, ProcessRun
    from wama.common.services import card_history, process_runs, setting_tracks
    from wama.common.utils.batch_views import columns_snapshot, settings_saved
    from wama.common.utils.derived_cards import settings_follow
    from wama.common.utils.process_control import end_passes
    from wama.common.utils.file_references import relocated_list
    from wama.common.utils.output_formats import NATIVE_FIELD
    model, columns = type(item), _columns(type(item))
    moved = {}                     # {fichier de la version: chemin rendu à la card} — le même : un pointeur

    def put_back(rel: str, held: dict) -> str:
        """La card pointe de nouveau le fichier gardé `rel` ; rend son chemin."""
        if not _on_disk(rel):
            raise ValueError("Un fichier de cette version n'est plus sur le disque.")
        moved[rel] = rel
        return rel

    try:
        with _alone(item):
            present = model._base_manager.get(pk=item.pk)
            if getattr(present, 'status', None) in process_runs.OPEN_STATES:
                raise ValueError("Cette card est en cours de traitement : l'arrêter d'abord.")
            shown = item_at(app_id, present, number)
            version = shown.version_shown
            history = None
            if version.kept.get('files') is not None and version.kept['files'] != _files_now(app_id, present):
                from wama.common.services.card_inputs import give_back
                history = card_history.held(present, number)
                if keep_present and result_fields(app_id, present, _result_names(app_id, present)):
                    keep_version(app_id, present, user=user)
                    keep_present = False
                give_back(present, version, user=user)
                present = model._base_manager.get(pk=item.pk)
            names = [n for n in dict.fromkeys([*_result_names(app_id, present), *version.kept['contents']])
                     if n in columns]
            held = {}                                               # {fichier de résultat d'à présent: champ}
            for name in [*names, *([NATIVE_FIELD] if NATIVE_FIELD in columns else [])]:
                value = getattr(present, name, None)
                for rel in ([value.name] if isinstance(columns[name], FileField) and value
                            else _listed(present, name)):
                    held.setdefault(rel, name)
            values = {}
            for name in names:
                value = getattr(shown, name)
                if isinstance(columns[name], FileField):
                    values[name] = put_back(value.name, held) if value else ''
                elif _carries_files(present, name) and value:
                    values[name] = relocated_list(value, {rel: put_back(rel, held)
                                                          for rel in _listed(shown, name)})
                else:
                    values[name] = value
            # Son historique, lu d'abord : garder l'état présent peut écarter cette version (la limite
            # de versions du compte), et ses gestes avec elle.
            history = card_history.held(present, number) if history is None else history
            if keep_present and result_fields(app_id, present, _result_names(app_id, present)):
                keep_version(app_id, present, user=user)

            was = copy.copy(present)
            settings_names = _set_settings(present, version.settings)
            values.update({name: getattr(present, name) for name in settings_names})
            values.update({name: getattr(shown, name) for name in _restored_facts(present)
                           if name in (version.kept.get('facts') or {}) and name in columns
                           and not isinstance(columns[name], FileField)})
            values.update({name: value for name, value in
                           {'status': 'SUCCESS', 'progress': 100, 'error_message': ''}.items()
                           if name in columns})
            if NATIVE_FIELD in columns:
                values[NATIVE_FIELD] = columns[NATIVE_FIELD].get_default()
            model._base_manager.filter(pk=item.pk).update(**values)
            # La révision « version reprise » sort déjà la card du compte durable de sa répétition
            # (`batch_plan._counted_passes` lit la dernière) : sa note seule part, sa tâche reste.
            end_passes(present, durable=False)

            # Ses process redeviennent ceux de ce passage : leurs modèles, leurs mesures, leur état. Une
            # ligne nomme le résultat là où il était quand on l'a gardé (`source`, ou le nom d'une copie
            # d'avant le 2026-12-21) : elle désigne le fichier rendu à la card.
            back = {entry.get('source') or original_path(entry['path']): entry['path']
                    for entry in _kept_entries(present)
                    if entry.get('revision') == number and entry.get('path') in moved}
            runs = [_row_from(ProcessRun, row, process_runs.address(present))
                    for row in version.kept.get('runs') or ()]
            for run in runs:
                run.output_ref = back.get(run.output_ref, run.output_ref)
            process_runs.lines(present).delete()
            ProcessRun.objects.bulk_create(runs)
            # Ses pistes de réglage redeviennent celles de cette version (leur photo est dans ses runs),
            # et son HISTORIQUE celui de la version (étape 4 de `WAMA_COLLABORATION §7.0bis`).
            setting_tracks.restore(present, version.kept.get('tracks') or {},
                                   version.kept.get('track_bases') or {})
            card_history.take(present, number, rows=history)

            present = model._base_manager.get(pk=item.pk)
            for rel in linked_rows(model):
                rel.related_model._default_manager.filter(**{rel.field.name: present}).delete()
                rel.related_model._default_manager.bulk_create([
                    _row_from(rel.related_model, row, {rel.field.name: present})
                    for row in (version.kept.get('linked') or {}).get(rel.name) or ()])
            revision = record_revision(app_id, present, origin=ItemRevision.ORIGIN_RESTORED, user=user,
                                       model_keys=version.model_keys, instruction=version.instruction,
                                       output_fields=version.kept['contents'], settings=version.settings,
                                       working=True)
            if revision is None:
                raise ValueError("La reprise n'a pas pu être enregistrée.")
            # Le contenu est celui de la version : son empreinte aussi, même d'un fichier trop gros pour
            # que la trace d'un passage la calcule.
            shas = _shas_of(version)
            revision.outputs = [dict(ref, sha256=shas.get(ref.get('field')) or ref.get('sha256') or '')
                                for ref in revision.outputs or []]
            revision.save(update_fields=['outputs'])
    except OSError as failed:
        raise ValueError("Les fichiers de cette version n'ont pas pu être repris "
                         f"({failed.strerror or failed}).") from failed
    # Les fichiers APRÈS la base, comme une relance : ce que la card ne désigne plus et qui n'était qu'à elle.
    for rel, name in held.items():
        if rel not in moved.values():
            _discard(present, rel, name)
    settings_saved(present, [n for n in settings_names if getattr(was, n) != getattr(present, n)])
    settings_follow(present, columns_snapshot(was), user=user)   # comme tout réglage changé sur une source
    for take_back in _linked(app_id, 'restored').values():
        try:
            take_back(present)
        except Exception:                # la card est reprise ; ses cards dérivées gardent leur état
            logger.warning("[revisions] fichiers désignés par la version %s de %s#%s non repris", number,
                           app_id, item.pk, exc_info=True)
    from wama.common.services.result_evaluation import evaluate
    evaluate(app_id, present)
    return revision


def get_revision(app_id: str, item, number: int):
    """La révision `number` de `item`. Lève `LookupError` si elle n'existe pas."""
    revision = revisions_of(app_id, item).filter(number=number).first()
    if revision is None:
        raise LookupError(f"{app_id}:{type(item).__name__}#{getattr(item, 'pk', None)} "
                          f"n'a pas de révision {number}")
    return revision


def outputs_changed_since(revision, item=None) -> list:
    """Les champs dont le fichier a changé (ou disparu) depuis `revision` — ce qui rend
    l'historique HONNÊTE tant que les sorties ne sont pas immuables. Un fichier sans
    empreinte enregistrée n'est pas jugé ; une sortie TEXTE (`path` vide) ne l'est qu'avec
    l'élément sous la main (`item`), sa valeur vivant en base."""
    from django.core.files.storage import default_storage

    from wama.common.utils.provenance import sha256_of

    changed = []
    for ref in revision.outputs or []:
        recorded = ref.get('sha256') or ''
        if not recorded:
            continue
        path = ref.get('path') or ''
        if not path:
            # L'empreinte d'un PROCESS ne se recalcule pas sans sa glu : seule une autre
            # révision s'y compare.
            if item is not None and ref.get('field'):
                if (getattr(item, ref['field'], None) in (None, '')
                        or _value_fingerprint(item, ref['field']) != recorded):
                    changed.append(ref.get('field'))
            continue
        try:
            current = sha256_of(default_storage.path(path)) if path else ''
        except Exception:
            current = ''
        if current != recorded:
            changed.append(ref.get('field') or path)
    return changed


# ── Publication ────────────────────────────────────────────────────────────────────────

def publish(app_id: str, item, number: int, *, user, note: str = ''):
    """Publie la révision `number` : c'est elle qu'un hébergement montre. Republier la même révision
    met à jour sa note et sa date. Les droits sont vérifiés par l'appelant (la vue), comme
    pour le partage : seul le propriétaire publie (`WAMA_COLLABORATION §3.6`)."""
    from django.utils import timezone

    revision = get_revision(app_id, item, number)
    revision.published_at = timezone.now()
    revision.published_by = user
    revision.publish_note = note or ''
    revision.save(update_fields=['published_at', 'published_by', 'publish_note'])
    return revision


def unpublish(app_id: str, item, number: int):
    """Retire la révision `number` des publiées (elle reste dans l'historique)."""
    revision = get_revision(app_id, item, number)
    revision.published_at = None
    revision.published_by = None
    revision.save(update_fields=['published_at', 'published_by'])
    return revision
