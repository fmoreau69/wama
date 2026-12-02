"""
Révisions d'un élément — la brique de la marche 8a (`WAMA_COLLABORATION.md §7.1`).

CE QU'ELLE FAIT : garde, DANS la card, l'historique des états qu'un élément a reçus. Chaque
résultat produit donne une révision numérotée (réglages, sorties et leur empreinte,
instruction) ; une révision que l'on PUBLIE devient une version.
CE QU'ELLE NE FAIT PAS (encore — marches suivantes, §7.1) : restaurer un état d'un geste,
afficher l'historique au volet droit.
GARDER LES FICHIERS (2026-10-13, reste 2 de §7.2) — pour une app qui le DÉCLARE
(`keep_outputs`, le Writer d'abord) : chaque révision copie ses fichiers de sortie dans la liste
de la card (`KeptOutputsMixin`), et les `keep` dernières révisions + les publiées gardent les leurs ;
au-delà le fichier part, la révision reste et le dit (`purged`). Une relance réécrit toujours au
même chemin : c'est la COPIE qui ne s'écrase plus.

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
RESULT_DETAIL_KEYS = ('result_file', 'result_files', 'result_text')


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


def record_revision(app_id: str, item, *, origin: str = 'process', user=None, outcome=None,
                    model_keys=None, instruction: str = '', output_fields=None, values=None,
                    fingerprints=None):
    """Donne à `item` sa révision suivante. Rend la ligne créée, ou None si rien n'a pu
    être écrit (best-effort : ne lève jamais). `output_fields` : cf. `output_references`.
    `values` : `{champ: valeur}` des sorties de DONNÉE dont la valeur se GARDE dans la révision
    (`keep_values`) — une correction à la main d'un champ qui n'est pas un fichier.
    `fingerprints` : `{process: empreinte}` déclarées par les process (`fingerprint_references`)."""
    try:
        from django.db import IntegrityError, transaction
        from django.db.models import Max

        from wama.common.models import ItemRevision

        target = _target(app_id, item)
        values = dict(
            origin=origin,
            user=user if user is not None else getattr(item, 'user', None),
            outcome=outcome,
            model_keys=[str(k) for k in (model_keys or []) if k],
            instruction=instruction or '',
            settings=settings_snapshot(app_id, item),
            outputs=(keep_values(output_references(item, output_fields), values)
                     + fingerprint_references(fingerprints)),
        )
        # Deux résultats simultanés sur le même élément sont rares mais possibles (relance
        # pendant un traitement) : la contrainte d'unicité tranche, on reprend le numéro suivant.
        for _attempt in range(3):
            last = (ItemRevision.objects.filter(**target)
                    .aggregate(n=Max('number'))['n']) or 0
            try:
                with transaction.atomic():
                    revision = ItemRevision.objects.create(number=last + 1, **target, **values)
            except IntegrityError:
                continue
            keep_files(app_id, item, revision)
            return revision
        logger.warning("[revisions] numéro introuvable pour %s", target)
        return None
    except Exception as exc:
        logger.debug("[revisions] révision non enregistrée (%s: %s)", type(exc).__name__, exc)
        return None


# ── Valeurs gardées : la version d'un champ de DONNÉE (2026-11-16) ──────────────────────
# Un fichier corrigé à la main garde sa copie à côté de lui (`keep_files`). Un champ de DONNÉE
# corrigé à la main (la couche de corrections des détections) n'a pas de fichier : sa valeur se
# garde DANS la référence de la révision, à côté de son empreinte — décision de Fabien, « il faut
# les versions » : une correction enregistrée se reprend après la fermeture de la page. Même
# rétention que les fichiers (V3 : les dernières révisions et les publiées), sans déclaration
# d'app : rien n'est copié sur le disque.

#: Au-delà, la valeur n'est pas gardée (la révision reste, avec son empreinte) — la borne d'un
#: texte édité (`surfaces.MAX_TEXT_CHARS`).
MAX_KEPT_VALUE_CHARS = 2_000_000
VALUE_KEY = 'value'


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


def kept_value(app_id: str, item, number: int, field: str) -> tuple:
    """`(gardée, valeur)` du champ de donnée `field` à la révision `number` — `(False, None)`
    quand la révision n'a pas modifié ce champ, ou que sa valeur n'est plus gardée."""
    from wama.common.models import ItemRevision
    revision = ItemRevision.objects.filter(number=number, **_target(app_id, item)).first()
    for ref in (revision.outputs if revision is not None else None) or []:
        if ref.get('field') == field and VALUE_KEY in ref:
            return True, ref[VALUE_KEY]
    return False, None


def last_kept_value(app_id: str, item, field: str) -> tuple:
    """`(gardée, valeur)` de la DERNIÈRE révision qui garde la valeur de `field` — ce à quoi un
    enregistrement se compare pour ne pas faire deux versions du même état."""
    for revision in revisions_of(app_id, item):
        for ref in revision.outputs or []:
            if ref.get('field') == field and VALUE_KEY in ref:
                return True, ref[VALUE_KEY]
    return False, None


def keeps_value(revision, field: str) -> bool:
    """La révision garde-t-elle la valeur du champ de donnée `field` ?"""
    return any(ref.get('field') == field and VALUE_KEY in ref for ref in revision.outputs or [])


def prune_values(app_id: str, item, keep=None) -> int:
    """La rétention des VALEURS gardées sous un PLAFOND : seules celles des `keep` dernières
    révisions et des révisions publiées restent ; au-delà la valeur part, la révision reste et le
    dit (`purged`), comme un fichier purgé. Rend le nombre de références allégées. Sans plafond
    (défaut, décision de Fabien du 2026-12-02 : « on conserve tout ») : rien ne part."""
    if not keep:
        return 0
    revisions = revisions_of(app_id, item)
    stay = set(revisions.values_list('number', flat=True)[:keep])
    stay |= set(revisions.filter(published_at__isnull=False).values_list('number', flat=True))
    pruned = 0
    for revision in revisions.exclude(number__in=list(stay)):
        if not any(VALUE_KEY in ref for ref in revision.outputs or []):
            continue
        revision.outputs = [dict({k: v for k, v in ref.items() if k != VALUE_KEY}, purged=True)
                            if VALUE_KEY in ref else ref for ref in revision.outputs]
        revision.save(update_fields=['outputs'])
        pruned += 1
    return pruned


# ── Fichiers gardés (reste 2 de §7.2) ───────────────────────────────────────────────────

#: Le champ de la card qui porte les fichiers gardés (`common.models.KeptOutputsMixin`).
KEPT_FIELD = 'kept_outputs'
#: Sous-dossier, à côté du fichier vivant, où vivent ses copies de révision.
KEPT_FOLDER = 'revisions'

#: `{app: (plafond de révisions dont les fichiers se gardent ou None = toutes, champs gardés ou
#: None = tous)}` — rempli par `keep_outputs`, appelé depuis le `ready()` de l'app qui le déclare
#: (`processing.revisions` du manifeste) : ce module ne nomme aucune app. UNE déclaration, un
#: dictionnaire (2026-10-15) : deux tables se seraient désaccordées à la première restauration.
#: RÈGLE (décision de Fabien du 2026-12-02 : « il faut conserver tout avec les mêmes règles
#: qu'avant les versions ; l'utilisateur peut ensuite supprimer des versions depuis la card ») :
#: aucune version ne part d'elle-même — elle vit autant que sa card. Elle remplace le plafond
#: « 20 dernières + publiées » du 2026-10-13 ; un plafond ne vaut que DÉCLARÉ (`keep`).
_KEEPING = {}


def keep_outputs(app_id: str, keep=None, fields=None) -> None:
    """Déclare que `app_id` GARDE les fichiers de ses révisions — toutes, ou les `keep` dernières
    (+ les publiées) quand un plafond est déclaré. Son modèle d'élément hérite `KeptOutputsMixin`
    et déclare `kept_outputs` à la rétention.

    `fields` (2026-10-15, le composer) : les seules sorties dont la copie se garde. Une révision du
    rendu copierait sinon l'audio entier (≈ 100 Mo) à chaque passe, quand seule la partition
    s'édite. Sans `fields`, toutes — la règle du Writer, dont les sorties sont des textes."""
    _KEEPING[app_id] = (max(1, int(keep)) if keep else None, tuple(fields) if fields else None)


def keeps_outputs(app_id: str) -> bool:
    """`app_id` garde-t-il les fichiers de ses révisions ?"""
    return app_id in _KEEPING


def kept_count(app_id: str):
    """Le PLAFOND de révisions dont `app_id` garde les fichiers — None : toutes, ou l'app n'en
    garde pas (`keeps_outputs` le dit)."""
    return _KEEPING.get(app_id, (None, None))[0]


def kept_declaration(app_id: str):
    """La déclaration de `app_id` telle que le manifeste la porte (`processing.revisions`) :
    `{}` quand il garde tout, `'keep'` quand un plafond est déclaré, `'fields'` quand seules
    certaines sorties se gardent ; None si l'app ne garde rien. Lue par l'extraction
    (2026-11-01) : sans elle, la jumelle d'une app qui garde ses versions (le composer) naissait
    avec le champ mais sans la déclaration à la rétention."""
    if not keeps_outputs(app_id):
        return None
    keep, fields = _KEEPING[app_id]
    return {**({'keep': keep} if keep else {}), **({'fields': list(fields)} if fields else {})}


def keeps_field(app_id: str, field: str) -> bool:
    """La copie de la sortie `field` se garde-t-elle pour `app_id` ?"""
    if not keeps_outputs(app_id):
        return False
    fields = _KEEPING[app_id][1]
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
    """Copie les fichiers de sortie de `revision` dans la liste gardée de `item`, puis applique la
    rétention (`prune_kept`). Rend les entrées ajoutées. Rien pour une app qui ne garde pas, une
    sortie texte (sa valeur est en base, pas dans un fichier) ou un fichier absent. Best-effort :
    ne lève jamais — une copie manquée laisse la révision désigner le fichier vivant, comme avant."""
    if not keeps_outputs(app_id) or not hasattr(item, KEPT_FIELD):
        return []
    try:
        import os
        import shutil

        from django.conf import settings
        added = []
        for ref in revision.outputs or []:
            if not keeps_field(app_id, ref.get('field') or ''):
                continue
            path = ref.get('path') or ''
            source = os.path.join(settings.MEDIA_ROOT, path) if path else ''
            if not source or not os.path.isfile(source):
                continue
            rel = kept_path(path, revision.number)
            target = os.path.join(settings.MEDIA_ROOT, rel)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            partial = target + '.part'
            shutil.copyfile(source, partial)
            os.replace(partial, target)
            added.append({'path': rel, 'field': ref.get('field') or '',
                          'revision': revision.number, 'sha256': ref.get('sha256') or ''})
        if added:
            entries = _kept_entries(item) + added
            type(item).objects.filter(pk=item.pk).update(**{KEPT_FIELD: entries})
            setattr(item, KEPT_FIELD, entries)
            prune_kept(app_id, item)
        return added
    except Exception as exc:
        logger.warning("[revisions] fichiers de la révision %s non gardés (%s: %s)",
                       getattr(revision, 'number', '?'), type(exc).__name__, exc)
        return []


def prune_kept(app_id: str, item) -> list:
    """La rétention V3 : seuls les fichiers des `kept_count` dernières révisions et des révisions
    PUBLIÉES restent. Au-delà, le fichier part — s'il vit chez l'app de la card et que rien d'autre
    ne le désigne, les deux règles de `safe_delete_file` — et la révision le dit (`purged` sur sa
    référence, §7.1 « fichier purgé ») ; elle-même n'est jamais effacée. Rend les chemins retirés."""
    keep = kept_count(app_id)
    if not keep:
        return []
    import os

    from django.conf import settings

    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.queue_duplication import owns_file
    revisions = revisions_of(app_id, item)
    kept = set(revisions.values_list('number', flat=True)[:keep])
    kept |= set(revisions.filter(published_at__isnull=False).values_list('number', flat=True))
    entries = _kept_entries(item)
    stay, gone = [], []
    for entry in entries:
        (stay if entry.get('revision') in kept else gone).append(entry)
    if not gone:
        return []
    type(item).objects.filter(pk=item.pk).update(**{KEPT_FIELD: stay})
    setattr(item, KEPT_FIELD, stay)
    removed = []
    for entry in gone:
        rel = entry.get('path') or ''
        if rel and owns_file(item, rel) and not is_referenced_elsewhere(
                rel, label=item._meta.label, pk=item.pk, field=KEPT_FIELD):
            try:
                os.remove(os.path.join(settings.MEDIA_ROOT, rel))
                removed.append(rel)
            except OSError:
                pass
    by_number = {}
    for entry in gone:
        by_number.setdefault(entry.get('revision'), set()).add(entry.get('field'))
    for revision in revisions.filter(number__in=list(by_number)):
        fields = by_number[revision.number]
        revision.outputs = [dict(ref, purged=True) if ref.get('field') in fields else ref
                            for ref in revision.outputs or []]
        revision.save(update_fields=['outputs'])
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
