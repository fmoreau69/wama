"""
Révisions d'un élément — la brique de la marche 8a (`WAMA_COLLABORATION.md §7.1`).

CE QU'ELLE FAIT : garde, DANS la card, l'historique des états qu'un élément a reçus. Chaque
résultat produit donne une révision numérotée (réglages, sorties et leur empreinte,
instruction) ; une révision que l'on PUBLIE devient une version.
CE QU'ELLE NE FAIT PAS (encore — marches suivantes, §7.1) : restaurer un état d'un geste,
afficher l'historique au volet droit.
GARDER LES FICHIERS (2026-10-13, reste 2 de §7.2) — pour une app qui le DÉCLARE
(`keep_outputs`, le Writer d'abord) : chaque révision garde ses fichiers de sortie dans la liste
de la card (`KeptOutputsMixin`). Une relance réécrit toujours au même chemin : c'est la COPIE qui
ne s'écrase plus. Un contenu INCHANGÉ ne se recopie pas (Fabien, 2026-12-02 : « on ne recopie pas
un fichier inchangé, […] on pointe simplement vers le fichier inchangé ») : la version pointe la
copie — ou la valeur — que la card garde déjà sous la même empreinte.
COMBIEN EN GARDER — toutes, sauf si le compte a une limite (`accounts.limits`, `kept_versions`, 0
par défaut) : au-delà le contenu part, la révision reste et le dit (`purged`). Une card supprimée
emporte ses versions (`forget`).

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
                    fingerprints=None, settings=None):
    """Donne à `item` sa révision suivante. Rend la ligne créée, ou None si rien n'a pu
    être écrit (best-effort : ne lève jamais). `output_fields` : cf. `output_references`.
    `values` : `{champ: valeur}` des sorties de DONNÉE dont la valeur se GARDE dans la révision
    (`keep_values`) — une correction à la main d'un champ qui n'est pas un fichier.
    `fingerprints` : `{process: empreinte}` déclarées par les process (`fingerprint_references`).
    `settings` : les réglages de cet état quand ce ne sont pas ceux d'à présent."""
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
                keep_files(app_id, item, revision)
        if revision is None:
            logger.warning("[revisions] numéro introuvable pour %s", target)
            return None
        apply_limit(app_id, item)
        return revision
    except Exception as exc:
        logger.debug("[revisions] révision non enregistrée (%s: %s)", type(exc).__name__, exc)
        return None


def keep_current_result(app_id: str, item) -> int:
    """Garde le résultat PRÉSENT d'une card qu'une relance va remplacer, s'il n'est dans aucune
    version — il date d'avant que les versions ne gardent les valeurs (2026-12-02) : sans ce geste, la
    première relance d'une ancienne transcription effaçait son texte sans retour. Il rejoint la
    dernière révision produite par un traitement, dont c'est le résultat (ses réglages et ses modèles
    sont les bons) ; une card sans révision en reçoit une, aux réglages inconnus. Rend le nombre de
    champs gardés. Best-effort."""
    try:
        values = result_values(item, result_fields(app_id, item))
        known = {ref.get('field') for revision in revisions_of(app_id, item)
                 for ref in revision.outputs or [] if VALUE_KEY in ref}
        values = {name: value for name, value in values.items() if name not in known}
        if not values:
            return 0
        last = revisions_of(app_id, item).filter(origin='process').first()
        if last is None:
            return len(values) if record_revision(app_id, item, output_fields=list(values),
                                                  values=values, settings={}) else 0
        with _alone(item):
            last.refresh_from_db()
            last.outputs = ([ref for ref in last.outputs or [] if ref.get('field') not in values]
                            + keep_values(output_references(item, list(values)), values))
            last.save(update_fields=['outputs'])
        return len(values)
    except Exception as exc:
        logger.warning("[revisions] résultat présent de %s non gardé (%s: %s)", _target(app_id, item),
                       type(exc).__name__, exc)
        return 0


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


def keep_values(references: list, values) -> list:
    """Les références de sortie, celles des champs de `values` portant leur VALEUR (`VALUE_KEY`).
    Une valeur trop lourde ou qui ne se sérialise pas n'est pas gardée — la référence le reste."""
    if not values:
        return references
    out = []
    for ref in references:
        name = ref.get('field')
        if name in values and not ref.get('path'):
            safe = json_safe(values[name])
            try:
                if len(json.dumps(safe)) <= MAX_KEPT_VALUE_CHARS:
                    ref = dict(ref, **{VALUE_KEY: safe})
            except (TypeError, ValueError):
                pass
        out.append(ref)
    return out


def share_values(app_id: str, item, references: list) -> list:
    """Les références, une valeur INCHANGÉE remplacée par un renvoi (`VALUE_FROM`) à la révision qui
    la porte : même champ, même empreinte que la dernière révision qui a noté ce champ."""
    wanted = {ref['field'] for ref in references if VALUE_KEY in ref}
    if not wanted:
        return references
    last = {}
    for number, outputs in (revisions_of(app_id, item).values_list('number', 'outputs')
                            .iterator(chunk_size=1)):
        for ref in outputs or []:
            if ref.get('field') in wanted and ref['field'] not in last:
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


def _within(app_id: str, item, keep: int, held) -> set:
    """Parmi `held` (`(numéro, champ)` dont la card garde le contenu), ceux qui restent sous une limite
    de `keep` versions : pour chaque version gardée — les `keep` dernières et les publiées —, l'état de
    CHAQUE champ à ce moment-là, c'est-à-dire son contenu le plus récent à cette version. Une version
    qui n'a pas réécrit la partition est faite de la partition d'avant : la lui retirer la rendrait
    fausse, et le contenu courant d'un champ ne part donc jamais."""
    revisions = revisions_of(app_id, item)
    kept = set(revisions.values_list('number', flat=True)[:keep])
    kept |= set(revisions.filter(published_at__isnull=False).values_list('number', flat=True))
    stay = set()
    for field in {field for _number, field in held}:
        numbers = sorted(number for number, name in held if name == field)
        stay.add((numbers[-1], field))
        for version in kept:
            before = [number for number in numbers if number <= version]
            if before:
                stay.add((before[-1], field))
    return stay


def _holds_value(ref) -> bool:
    return VALUE_KEY in ref or bool(ref.get(VALUE_FROM))


def prune_values(app_id: str, item, keep: int = 0) -> int:
    """Ne garde que les VALEURS des `keep` dernières versions et des publiées (`_within`) ; au-delà la
    valeur part, la révision reste et le dit (`purged`), comme un fichier purgé. `keep` à 0 : sans
    limite, rien ne part. Une valeur qu'une version GARDÉE désigne (`VALUE_FROM`) passe chez elle avant
    que son porteur ne s'allège. Rend le nombre de révisions allégées."""
    if not keep:
        return 0
    with _alone(item):
        revisions = list(revisions_of(app_id, item).order_by('number'))
        held = {(r.number, ref.get('field')) for r in revisions for ref in r.outputs or []
                if _holds_value(ref)}
        gone = held - _within(app_id, item, keep, held)
        if not gone:
            return 0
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
    """Déclare que `app_id` GARDE les fichiers de ses révisions. Son modèle d'élément hérite
    `KeptOutputsMixin` et déclare `kept_outputs` à la rétention.

    `fields` (2026-10-15, le composer) : les seules sorties dont la copie se garde. Une révision du
    rendu copierait sinon l'audio entier (≈ 100 Mo) à chaque passe, quand seule la partition
    s'édite. Sans `fields`, toutes — la règle du Writer, dont les sorties sont des textes.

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


def keep_files(app_id: str, item, revision) -> list:
    """Garde les fichiers de sortie de `revision` dans la liste de `item`. Un contenu que la card
    garde DÉJÀ (même champ, même empreinte) n'est pas recopié : l'entrée pointe cette copie. Rend
    les entrées ajoutées. Rien pour une app qui ne garde pas, une sortie texte (sa valeur est en
    base, pas dans un fichier) ou un fichier absent. Best-effort : ne lève jamais — une copie
    manquée laisse la révision désigner le fichier vivant, comme avant."""
    if not keeps_outputs(app_id) or not hasattr(item, KEPT_FIELD):
        return []
    try:
        import os
        import shutil

        from django.conf import settings
        entries = _kept_entries(item)
        added = []
        for ref in revision.outputs or []:
            field, path = ref.get('field') or '', ref.get('path') or ''
            if not keeps_field(app_id, field):
                continue
            source = os.path.join(settings.MEDIA_ROOT, path) if path else ''
            if not source or not os.path.isfile(source):
                continue
            sha = ref.get('sha256') or ''
            rel = next((e['path'] for e in reversed(entries + added)
                        if sha and e.get('field') == field and e.get('sha256') == sha and e.get('path')
                        and os.path.isfile(os.path.join(settings.MEDIA_ROOT, e['path']))), '')
            if not rel:
                rel = kept_path(path, revision.number)
                target = os.path.join(settings.MEDIA_ROOT, rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                partial = target + '.part'
                shutil.copyfile(source, partial)
                os.replace(partial, target)
            added.append({'path': rel, 'field': field, 'revision': revision.number, 'sha256': sha})
        if added:
            entries = entries + added
            type(item).objects.filter(pk=item.pk).update(**{KEPT_FIELD: entries})
            setattr(item, KEPT_FIELD, entries)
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
    import os

    from django.conf import settings

    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.queue_duplication import owns_file
    with _alone(item):
        entries = _kept_entries(item)
        within = _within(app_id, item, keep, {(e.get('revision'), e.get('field')) for e in entries})
        stay, gone = [], []
        for entry in entries:
            (stay if (entry.get('revision'), entry.get('field')) in within else gone).append(entry)
        if not gone:
            return []
        type(item).objects.filter(pk=item.pk).update(**{KEPT_FIELD: stay})
        setattr(item, KEPT_FIELD, stay)
        by_number = {}
        for entry in gone:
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
        if any(e.get('field') == field and e.get('sha256') == current for e in _kept_entries(item)):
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
