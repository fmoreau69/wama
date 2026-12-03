"""
Révisions et versions d'un élément — la brique de la marche 8a (`WAMA_COLLABORATION.md §7.1`).

UNE RÉVISION ET UNE VERSION ne sont pas la même chose (règle ferme de Fabien, 2026-12-03) :
  - une RÉVISION est la TRACE d'un passage : réglages, modèles, empreinte des sorties. Automatique
    et légère, elle ne garde aucun contenu ; une relance remplace le résultat, comme toujours ;
  - une VERSION est une révision dont le CONTENU est gardé. « Créer une nouvelle version à la relance
    est un choix explicite de l'utilisateur. On ne le fait pas par défaut, ça évite d'empiler des
    couches de fichiers pour rien. » Ce choix est `keep_version` ; un enregistrement à la main dans une
    page d'édition en est un aussi (2026-11-16). Une card sans version ne voit rien de tout cela.
CE QU'UNE VERSION GARDE : tout le résultat de la card — ses valeurs dans la révision (`keep_values`),
ses fichiers, sorties intermédiaires des process comprises, en copie (`KeptOutputsMixin`). Un contenu
INCHANGÉ ne se recopie pas (Fabien, 2026-12-02 : « on pointe simplement vers le fichier inchangé ») : la
version pointe la copie — ou la valeur — que la card garde déjà sous la même empreinte.
VOIR une version, c'est voir la card telle qu'elle était : `item_at` rend l'élément portant le contenu et
les réglages de cette version, que l'aperçu et le détail communs lisent sans rien savoir d'elle.
LA COPIE DE TRAVAIL : une app qui le DÉCLARE (`keep_outputs` : le Writer ajuste sa mise en forme à partir
de la précédente) garde la copie du DERNIER état produit, marquée `working`. Le passage suivant la
remplace ; ce n'est pas une version.
COMBIEN EN GARDER — toutes, sauf si le compte a une limite (`accounts.limits`, `kept_versions`, 0
par défaut) : au-delà le contenu part, la révision reste et le dit (`purged`). Une version se supprime
aussi à la main (`delete_version`). Une card supprimée emporte ses versions (`forget`).

AUCUNE APP N'ÉCRIT SA RÈGLE ICI. Ce qu'on garde d'un élément se DÉRIVE :
  - ses réglages, de son schéma de paramètres (`schema_for_app`, params de contexte `item`) —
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

logger = logging.getLogger(__name__)

#: Nom du conteneur JSON des réglages hors colonnes (idiome params_storage, `views_gen`).
OPTIONS_CONTAINER = 'options'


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
    """Réglages de `item` à cet instant, dérivés du schéma de son app. `{}` sans schéma."""
    from wama.common.utils.param_schema import _pget, schema_for_app

    columns = _concrete_field_names(type(item))
    container = {}
    if OPTIONS_CONTAINER in columns:
        container = getattr(item, OPTIONS_CONTAINER, None) or {}
        if not isinstance(container, dict):
            container = {}
    snapshot = {}
    for param in schema_for_app(app_id):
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

    by_name = {f.name: f for f in type(item)._meta.get_fields() if getattr(f, 'concrete', False)}
    refs = []
    for field in (by_name.values() if fields is None else
                  [by_name[n] for n in fields if n in by_name]):
        if not isinstance(field, FileField):
            value = getattr(item, field.name, None)
            if fields is not None and value not in (None, ''):
                refs.append({'field': field.name, 'path': '', 'sha256': text_fingerprint(value)})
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
    by_name = {f.name: f for f in type(item)._meta.get_fields() if getattr(f, 'concrete', False)}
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
    by_name = {f.name: f for f in type(item)._meta.get_fields() if getattr(f, 'concrete', False)}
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
    return {'app': app_id or '', 'object_type': type(item).__name__,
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
                    fingerprints=None, settings=None, working=False):
    """Donne à `item` sa révision suivante. Rend la ligne créée, ou None si rien n'a pu
    être écrit (best-effort : ne lève jamais). `output_fields` : cf. `output_references`.
    `values` : `{champ: valeur}` des sorties de DONNÉE dont la valeur se GARDE dans la révision
    (`keep_values`) — une correction à la main d'un champ qui n'est pas un fichier.
    `fingerprints` : `{process: empreinte}` déclarées par les process (`fingerprint_references`).
    `settings` : les réglages de cet état quand ce ne sont pas ceux d'à présent.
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
        )
        references = keep_values(output_references(item, output_fields), values)
        revision = None
        with _alone(item):
            outputs = share_values(app_id, item, references) + fingerprint_references(fingerprints)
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
        return revision
    except Exception as exc:
        logger.debug("[revisions] révision non enregistrée (%s: %s)", type(exc).__name__, exc)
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


def _result_revision(app_id: str, item, references: list):
    """La révision dont le résultat PRÉSENT de `item` est l'état : la dernière, quand rien n'a changé
    depuis ce qu'elle et les précédentes ont noté ; None quand il a été retouché sans trace (une page à
    enregistrement automatique pas encore « Terminée »). Une empreinte absente ne contredit rien."""
    noted = {}
    for outputs in revisions_of(app_id, item).values_list('outputs', flat=True):
        for ref in outputs or []:
            if ref.get('field'):
                noted.setdefault(ref['field'], ref.get('sha256') or '')
    for ref in references:
        known = noted.get(ref['field'])
        if known and ref.get('sha256') and known != ref['sha256']:
            return None
    return current_revision(app_id, item)


def _facts(item, settings) -> dict:
    """Les FAITS de la card qu'un passage écrit à côté de son résultat (moteur employé, durées, tailles,
    dates) : ses colonnes scalaires, ni réglages ni contenus. Une version les garde pour se relire telle
    qu'elle était (`item_at`)."""
    return {f.name: json_safe(getattr(item, f.name)) for f in type(item)._meta.concrete_fields
            if not f.is_relation and not f.primary_key and not _is_content_field(f)
            and f.name not in (settings or {})}


def keep_version(app_id: str, item, *, user=None):
    """GARDE l'état présent de `item` comme une VERSION — le choix explicite de l'utilisateur, avant une
    relance ou à tout moment (Fabien, 2026-12-03). Le contenu rejoint la révision qui l'a produit : ses
    réglages et ses modèles sont ceux de cet état, même si l'utilisateur vient de les changer pour la
    relance. Un état retouché depuis sans trace reçoit la sienne. Rend la révision.

    Contrairement à la trace d'un passage, un échec SE DIT (`ValueError`) : la relance qui suit efface."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.file_references import relocated_list
    if getattr(item, 'status', None) in OPEN_STATES:
        raise ValueError("Cette card est en cours de traitement : son résultat est en train de changer.")
    fields = result_fields(app_id, item, _noted_fields(app_id, item))
    if not fields:
        raise ValueError("Cette card n'a pas encore de résultat à garder.")
    files = [name for name in fields if _carries_files(item, name)]
    if files and not hasattr(item, KEPT_FIELD):
        raise ValueError("Cette application ne garde pas encore les fichiers de ses versions.")
    references = [dict(ref, sha256=ref['sha256'] or _whole_sha(ref['path']))
                  for ref in output_references(item, fields)]
    with _alone(item):
        revision = _result_revision(app_id, item, references)
        if revision is None:
            last = current_revision(app_id, item)
            # L'état d'une card sans trace (d'avant les révisions) : ses réglages sont inconnus.
            revision = record_revision(app_id, item, user=user, output_fields=fields,
                                       origin='process' if last is None else 'manual',
                                       settings={} if last is None else last.settings)
            if revision is None:
                raise ValueError("La version n'a pas pu être enregistrée.")
        copies = _copy_outputs(item, revision, [ref for ref in references if ref['field'] in files])
        values = {}
        for name, value in result_values(item, fields).items():
            moved = {entry['source']: entry['path'] for entry in copies
                     if entry['field'] == name and entry.get('source')}
            values[name] = relocated_list(json_safe(value), moved) if moved else value
        noted = share_values(app_id, item, keep_values(references, values, limit=None),
                             before=revision.number)
        held = {ref.get('field') for ref in revision.outputs or [] if _holds_value(ref)}
        revision.outputs = ([ref for ref in revision.outputs or [] if FACTS_KEY not in ref
                             and (ref.get('field') in held or ref.get('field') not in fields)]
                            + [ref for ref in noted if ref['field'] not in held]
                            + [{FACTS_KEY: _facts(item, revision.settings)}])
        revision.save(update_fields=['outputs'])
    apply_limit(app_id, item)
    return revision


# ── Valeurs gardées : la version d'un champ de DONNÉE (2026-11-16) ──────────────────────
# Un fichier corrigé à la main garde sa copie à côté de lui (`keep_files`). Un champ de DONNÉE
# corrigé à la main (la couche de corrections des détections) n'a pas de fichier : sa valeur se
# garde DANS la référence de la révision, à côté de son empreinte — décision de Fabien, « il faut
# les versions » : une correction enregistrée se reprend après la fermeture de la page. Même
# conservation que les fichiers (la limite du compte), sans déclaration d'app : rien n'est copié
# sur le disque.

#: Au-delà, la valeur n'est pas gardée (la révision reste, avec son empreinte) — la borne d'un
#: texte édité (`surfaces.MAX_TEXT_CHARS`).
MAX_KEPT_VALUE_CHARS = 2_000_000
VALUE_KEY = 'value'
#: Le numéro de la révision qui PORTE la valeur, quand elle n'a pas changé depuis : la donnée n'est
#: écrite qu'une fois. Il désigne toujours le porteur, jamais un autre renvoi.
VALUE_FROM = 'value_from'
#: La référence d'une VERSION qui porte les faits de la card à ce moment-là (`_facts`) : ni champ ni chemin.
FACTS_KEY = 'facts'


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
    les révisions d'avant celle-ci comptent (garder une version rejoint une révision existante)."""
    wanted = {ref['field'] for ref in references if VALUE_KEY in ref}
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
        if VALUE_KEY in ref and holder and sha == ref.get('sha256'):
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


def last_kept_value(app_id: str, item, field: str) -> tuple:
    """`(gardée, valeur)` de la DERNIÈRE révision qui garde la valeur de `field` — ce à quoi un
    enregistrement se compare pour ne pas faire deux versions du même état."""
    for revision in revisions_of(app_id, item):
        if keeps_value(revision, field):
            return kept_value(app_id, item, revision.number, field)
    return False, None


def keeps_value(revision, field: str) -> bool:
    """La révision garde-t-elle la valeur du champ de donnée `field` (chez elle, ou par renvoi) ?"""
    return any(ref.get('field') == field and (VALUE_KEY in ref or ref.get(VALUE_FROM))
               for ref in revision.outputs or [])


def _state_at(held, versions) -> set:
    """Parmi `held` (`(numéro, champ)` dont la card garde le contenu), ce dont sont FAITES les versions
    `versions` : pour chacune, le contenu le plus récent de CHAQUE champ à ce moment-là. Une version qui
    n'a pas réécrit la partition est faite de la partition d'avant : la lui retirer la rendrait fausse."""
    stay = set()
    for field in {field for _number, field in held}:
        numbers = sorted(number for number, name in held if name == field)
        for version in versions:
            before = [number for number in numbers if number <= version]
            if before:
                stay.add((before[-1], field))
    return stay


def _within(app_id: str, item, keep: int, held) -> set:
    """Parmi `held`, ce qui reste sous une limite de `keep` VERSIONS : l'état des `keep` dernières et des
    publiées (`_state_at`), et le contenu courant de chaque champ, qui ne part jamais."""
    kept = set(sorted(version_numbers(app_id, item), reverse=True)[:keep])
    kept |= set(revisions_of(app_id, item).filter(published_at__isnull=False)
                .values_list('number', flat=True))
    last = {}
    for number, field in held:
        last[field] = max(number, last.get(field, 0))
    return _state_at(held, kept) | {(number, field) for field, number in last.items()}


def _holds_value(ref) -> bool:
    return VALUE_KEY in ref or bool(ref.get(VALUE_FROM))


def prune_values(app_id: str, item, keep: int = 0) -> int:
    """Ne garde que les VALEURS des `keep` dernières versions et des publiées (`_within`) ; au-delà la
    valeur part, la révision reste et le dit (`purged`), comme un fichier purgé. `keep` à 0 : sans
    limite, rien ne part. Une valeur qu'une version GARDÉE désigne (`VALUE_FROM`) passe chez elle avant
    que son porteur ne s'allège. Rend le nombre de révisions allégées."""
    if not keep:
        return 0
    held = _held_values(app_id, item)
    return _drop_values(app_id, item, held - _within(app_id, item, keep, held))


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


def apply_limit(app_id: str, item) -> None:
    """Applique à `item` la limite de versions de son PROPRIÉTAIRE (`accounts.limits`) — son choix
    et celle qu'un administrateur lui impose. 0 : sans limite, rien ne part. Best-effort."""
    try:
        from wama.accounts.limits import KEPT_VERSIONS, by_user
        owner = getattr(item, 'user', None)
        keep = by_user(KEPT_VERSIONS, only=owner).get(owner.pk) if owner is not None else 0
        if keep:
            prune_kept(app_id, item, keep)
            prune_values(app_id, item, keep)
    except Exception as exc:
        logger.warning("[revisions] limite de versions non appliquée à %s (%s: %s)",
                       _target(app_id, item), type(exc).__name__, exc)


def forget(item) -> int:
    """Une card supprimée emporte ses VERSIONS (2026-12-02) : elles portent le contenu de ses
    résultats, qui ne doit pas lui survivre. Sa mesure de qualité, rangée à part
    (`ResultEvaluation`), continue de compter pour son modèle. Rend le nombre de lignes retirées."""
    from wama.common.models import ItemRevision
    from wama.common.utils.detail_registry import DetailRegistry
    apps = {item._meta.app_label, DetailRegistry.surface_of(type(item)) or item._meta.app_label}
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


def kept_path(path: str, number: int) -> str:
    """Où vit la copie de `path` pour la révision `number` : à côté de lui, dans `revisions/`,
    numérotée — `…/drafts/7_draft.md` → `…/drafts/revisions/7_draft.r3.md`."""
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


def _field_paths(item, name: str, path: str = '') -> list:
    """Les chemins (relatifs à MEDIA_ROOT) des fichiers du champ `name` ; `path` : celui que la référence
    d'un champ fichier porte déjà, sinon ceux de sa liste déclarée."""
    from wama.common.utils.file_references import listed_paths
    return [path] if path else [rel for field, rel in listed_paths(item) if field == name]


def _whole_sha(path: str) -> str:
    """L'empreinte d'un fichier de MEDIA, quel que soit son poids : une version d'une longue vidéo inchangée
    se reconnaît elle aussi (`sha256_of` s'arrête à 512 Mo, pour ne pas ralentir chaque passage)."""
    import os

    from django.conf import settings

    from wama.common.utils.provenance import sha256_of
    return sha256_of(os.path.join(settings.MEDIA_ROOT, path), limite=float('inf')) if path else ''


def _copy_outputs(item, revision, references: list, *, working=False) -> list:
    """Garde dans la liste de `item` les fichiers que nomment `references`, pour `revision`. Un contenu que
    la card garde DÉJÀ (même champ, même empreinte) n'est pas recopié : l'entrée pointe cette copie. Une
    entrée : `{path, field, revision, sha256}`, plus `source` (le chemin d'origine, pour un fichier d'une
    liste) et `working` (copie de travail, pas une version). Rend les entrées ajoutées."""
    import os
    import shutil

    from django.conf import settings
    entries = _kept_entries(item)
    added = []
    for ref in references:
        field, path = ref.get('field') or '', ref.get('path') or ''
        for rel_source in _field_paths(item, field, path):
            source = os.path.join(settings.MEDIA_ROOT, rel_source)
            if not os.path.isfile(source):
                continue
            sha = ref.get('sha256') or '' if path else _whole_sha(rel_source)
            rel = next((e['path'] for e in reversed(entries + added)
                        if sha and e.get('field') == field and e.get('sha256') == sha and e.get('path')
                        and os.path.isfile(os.path.join(settings.MEDIA_ROOT, e['path']))), '')
            if not rel:
                rel = kept_path(rel_source, revision.number)
                target = os.path.join(settings.MEDIA_ROOT, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                partial = target + '.part'
                shutil.copyfile(source, partial)
                os.replace(partial, target)
            entry = {'path': rel, 'field': field, 'revision': revision.number, 'sha256': sha}
            if not path:
                entry['source'] = rel_source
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
        added = _copy_outputs(item, revision, [ref for ref in revision.outputs or [] if ref.get('path')
                                               and keeps_field(app_id, ref.get('field') or '')],
                              working=working)
        if working and added:
            held = {(e.get('revision'), e.get('field')) for e in _kept_entries(item)}
            last = {}
            for number, field in held:
                last[field] = max(number, last.get(field, 0))
            stay = _state_at(held, set(last.values()))
            _drop_files(app_id, item, {(e.get('revision'), e.get('field')) for e in _kept_entries(item)
                                       if e.get('working')} - stay, say=False)
        return added
    except Exception as exc:
        logger.warning("[revisions] fichiers de la révision %s non gardés (%s: %s)",
                       getattr(revision, 'number', '?'), type(exc).__name__, exc)
        return []


def prune_kept(app_id: str, item, keep: int = 0) -> list:
    """Ne garde que les fichiers des `keep` dernières versions et des PUBLIÉES (`_within` ; 0 : tous).
    Au-delà, le fichier part — s'il vit chez l'app de la card, qu'aucune version gardée ne le pointe et
    que rien d'autre ne le désigne, les règles de `safe_delete_file` — et la révision le dit (`purged`
    sur sa référence, §7.1 « fichier purgé ») ; elle-même n'est jamais effacée. Rend les chemins
    retirés."""
    if not keep or not hasattr(item, KEPT_FIELD):
        return []
    held = {(e.get('revision'), e.get('field')) for e in _kept_entries(item)}
    working = {(e.get('revision'), e.get('field')) for e in _kept_entries(item) if e.get('working')}
    return _drop_files(app_id, item, held - _within(app_id, item, keep, held) - working)


def _drop_files(app_id: str, item, dropped: set, *, say=True) -> list:
    """Retire de la liste les copies `dropped` (`{(numéro, champ)}`) et efface celles que plus rien ne
    pointe ; `say` : la révision dit que son contenu est parti (pas pour une copie de travail remplacée,
    que personne n'avait gardée). Rend les chemins effacés."""
    if not dropped:
        return []
    import os

    from django.conf import settings

    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.queue_duplication import owns_file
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
    removed = []
    for rel in dict.fromkeys(entry.get('path') or '' for entry in gone):
        if rel and rel not in still_pointed and owns_file(item, rel) and not is_referenced_elsewhere(
                rel, label=item._meta.label, pk=item.pk, field=KEPT_FIELD):
            try:
                os.remove(os.path.join(settings.MEDIA_ROOT, rel))
                removed.append(rel)
            except OSError:
                pass
    return removed


def _unkept_state_origin(item, field: str) -> str:
    """D'où vient un état qu'aucune copie gardée ne porte : le fichier FOURNI quand aucun process
    de l'élément ne déclare ce champ en sortie (la partition importée), un traitement sinon.
    La DÉCLARATION, pas `produced_fields` : celui-ci suit le modèle choisi, et une partition
    extraite resterait « fournie » sur une card passée depuis à un modèle sans extraction."""
    from wama.common.models import ItemRevision
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(item)
    if pipeline is None or any(field in spec.outputs for spec in pipeline.specs):
        return ItemRevision.ORIGIN_PROCESS
    return ItemRevision.ORIGIN_SUPPLIED


def ensure_kept(app_id: str, item, field: str):
    """Garde l'état PRÉSENT du fichier `field` avant qu'une correction à la main ne le réécrive
    en place (2026-10-15, surface « Éditer la partition » du composer).

    Un état qu'aucune copie gardée ne porte vient d'un traitement joué AVANT que l'app ne garde
    ses sorties, ou de l'utilisateur qui l'a fourni (une correction à la main est toujours gardée,
    et la dernière révision n'est jamais purgée) : sans ce geste, la 1ʳᵉ correction effaçait
    l'original sans retour. Il devient une révision qui dit son origine réelle
    (`_unkept_state_origin`). Rend la révision créée, ou None (rien à garder, app qui ne garde
    pas). Best-effort."""
    if not keeps_field(app_id, field) or not hasattr(item, KEPT_FIELD):
        return None
    try:
        from wama.common.utils.provenance import sha256_of
        value = getattr(item, field, None)
        if not getattr(value, 'name', ''):
            return None
        current = sha256_of(value.path)
        entries = _kept_entries(item)
        same = [e for e in entries if e.get('field') == field and e.get('sha256') == current]
        if same:
            # L'état produit que la main va réécrire : sa copie de travail devient une version.
            if all(e.get('working') for e in same):
                same[-1].pop('working')
                _write_entries(item, entries)
            return None
        return record_revision(app_id, item, origin=_unkept_state_origin(item, field),
                               output_fields=[field])
    except Exception as exc:
        logger.warning("[revisions] état présent de %s non gardé (%s: %s)", field,
                       type(exc).__name__, exc)
        return None


def kept_file(app_id: str, item, number: int, field: str) -> str:
    """Le fichier GARDÉ du champ `field` à la révision `number` (chemin relatif à MEDIA_ROOT), ''
    s'il n'y en a pas (révision sans ce champ, fichier purgé, app qui ne garde pas)."""
    for entry in list(getattr(item, KEPT_FIELD, None) or []):
        if entry.get('revision') == number and entry.get('field') == field:
            return entry.get('path') or ''
    return ''


# ── Lecture ────────────────────────────────────────────────────────────────────────────

def revisions_of(app_id: str, item):
    """Toutes les révisions de `item`, la plus récente d'abord."""
    from wama.common.models import ItemRevision
    return ItemRevision.objects.filter(**_target(app_id, item)).order_by('-number')


def current_revision(app_id: str, item):
    """La dernière révision de `item`, ou None s'il n'a encore rien produit."""
    return revisions_of(app_id, item).first()


def published_revision(app_id: str, item):
    """La dernière révision PUBLIÉE — la version qu'un hébergement montre. None si aucune."""
    return (revisions_of(app_id, item).filter(published_at__isnull=False)
            .order_by('-published_at', '-number').first())


def _kept_contents(app_id: str, item) -> set:
    """`{(numéro, champ)}` de tout contenu qu'une VERSION garde : valeurs et fichiers, copies de travail
    exclues."""
    entries = _kept_entries(item) if hasattr(item, KEPT_FIELD) else []
    return _held_values(app_id, item) | {
        (e.get('revision'), e.get('field')) for e in entries if not e.get('working')}


def version_numbers(app_id: str, item) -> set:
    """Les numéros des révisions de `item` qui sont des VERSIONS : leur contenu est gardé."""
    return {number for number, _field in _kept_contents(app_id, item)}


def versions_of(app_id: str, item) -> list:
    """Les versions de `item`, la plus récente d'abord. Vide pour une card qui n'en a pas."""
    return list(revisions_of(app_id, item).filter(number__in=version_numbers(app_id, item))
                .select_related('user'))


def item_at(app_id: str, item, number: int):
    """`item` tel qu'il était à la VERSION `number` : un élément à part, jamais enregistrable, portant le
    contenu et les réglages de cette version. L'aperçu, le détail et la mesure communs le lisent comme ils
    lisent la card — une version n'a pas de rendu à elle. Lève `LookupError` pour ce qui n'en est pas une.

    Chaque champ de résultat vaut ce qu'il valait alors : le contenu gardé par cette version ou, si elle ne
    l'a pas réécrit, par la précédente qui l'a fait (`_state_at`) ; un champ que seul un passage plus récent
    a écrit est vide. Un contenu qui n'est plus gardé l'est aussi — jamais celui d'un autre passage."""
    import copy

    from django.db.models import FileField

    from wama.common.services.process_pipeline import PRELOADED
    contents = _kept_contents(app_id, item)
    if number not in {n for n, _field in contents}:
        raise LookupError(f"La card n'a pas de version {number}.")
    revision = get_revision(app_id, item, number)
    shown = copy.copy(item)
    shown._state = copy.copy(item._state)
    shown.save = shown.delete = _read_only
    shown.version_shown = revision
    # Les lignes des process sont celles du DERNIER passage : ses modèles et ses mesures n'ont rien à
    # dire d'une version (`AppPipeline.rows` les lit ici avant la base).
    setattr(shown, PRELOADED, [])
    columns = {f.name: f for f in type(item)._meta.concrete_fields}
    for name, value in (revision.settings or {}).items():
        if name in columns and not columns[name].is_relation and not isinstance(columns[name], FileField):
            setattr(shown, name, value)
    facts = next((ref[FACTS_KEY] for ref in revision.outputs or [] if FACTS_KEY in ref), {})
    for name, value in facts.items():
        if name in columns:
            setattr(shown, name, columns[name].to_python(value))
    if 'status' in columns:          # une version est l'état d'un succès, quoi que fasse la card depuis
        shown.status = 'SUCCESS'
    then = {field: n for n, field in _state_at(contents, {number})}
    for name in result_fields(app_id, item, _noted_fields(app_id, item)) + list(then):
        if name not in columns:
            continue
        holder = then.get(name)
        if isinstance(columns[name], FileField):
            setattr(shown, name, kept_file(app_id, item, holder, name) if holder else '')
        else:
            kept, value = kept_value(app_id, item, holder, name) if holder else (False, None)
            setattr(shown, name, value if kept else columns[name].get_default())
    return shown


def _read_only(*_args, **_kwargs):
    raise RuntimeError("Une version se regarde : elle ne s'enregistre pas et ne s'efface pas comme une card.")


def version_rows(app_id: str, item) -> list:
    """Les versions de `item` telles qu'on les LISTE — le volet, l'assistant : numéro, date, origine,
    auteur, modèles employés, publiée, et si le résultat présent de la card est celui-là."""
    from wama.common.models import ItemRevision
    from wama.common.utils.card_chips import catalog_names
    # Une clé UUID (monde Lab) n'a pas de révision : elles s'adressent par un numéro.
    found = versions_of(app_id, item) if isinstance(item.pk, int) else []
    if not found:
        return []
    labels = dict(ItemRevision.ORIGIN_CHOICES)
    names = catalog_names({key for revision in found for key in revision.model_keys or []})
    present = current_revision(app_id, item)
    return [{'number': r.number,
             'created_at': r.created_at.isoformat(),
             'origin': r.origin,
             'origin_label': str(labels.get(r.origin, r.origin)),
             'user': (r.user.get_full_name() or r.user.username) if r.user else '',
             'models': [names.get(key) or key for key in r.model_keys or []],
             'published': r.published_at is not None,
             'current': r.number == present.number} for r in found]


def delete_version(app_id: str, item, number: int) -> None:
    """Supprime la VERSION `number` : son contenu part, sauf ce dont une version gardée est encore faite
    (`_state_at`) ou pointe encore ; la trace du passage reste. Lève `LookupError` si ce n'en est pas une."""
    contents = _kept_contents(app_id, item)
    numbers = {n for n, _field in contents}
    if number not in numbers:
        raise LookupError(f"La card n'a pas de version {number}.")
    needed = _state_at(contents, numbers - {number})
    gone = {(n, field) for n, field in contents if n == number} - needed
    _drop_values(app_id, item, gone)
    if hasattr(item, KEPT_FIELD):
        _drop_files(app_id, item, gone)
    revision = get_revision(app_id, item, number)
    revision.outputs = [ref for ref in revision.outputs or [] if FACTS_KEY not in ref]
    revision.save(update_fields=['outputs'])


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
                value = getattr(item, ref.get('field') or '', None)
                if value in (None, '') or text_fingerprint(value) != recorded:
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
    """Publie la révision `number` : elle devient une VERSION. Republier la même révision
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
    """Retire la révision `number` des versions publiées (elle reste dans l'historique)."""
    revision = get_revision(app_id, item, number)
    revision.published_at = None
    revision.published_by = None
    revision.save(update_fields=['published_at', 'published_by'])
    return revision
