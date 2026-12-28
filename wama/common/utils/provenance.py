"""PROVENANCE D'UNE ENTRÉE — d'où vient le fichier qu'une card consomme.

Le LIEN qui manquait entre la source de vérité (médiathèque, temp, montage, URL) et la copie
de travail d'une card. Décision Fabien du 2026-09-07, motivée dans `MEDIA_STORAGE_TIERING §8.7`
et dans la docstring du modèle `common.models.InputProvenance`.

CE QUE CE MODULE FAIT, ET CE QU'IL NE FAIT PAS
    Il ENREGISTRE et il RELIT. Il ne copie rien, ne supprime rien, ne décide de rien : les
    briques d'import gardent leur travail, elles gagnent seulement la mémoire de ce qu'elles
    ont fait. C'est délibéré — `send_to.py` a montré la bonne forme, « ce module ne fait que
    les relier ».

⚠ AUCUNE APP N'ÉCRIT SA RÈGLE ICI. Les appelants, tels que câblés au 2026-09-22 :
    `copy_into_app_input` (quand on lui donne l'élément), le répartiteur « Envoyer vers » du
    gestionnaire de fichiers (`record_origin`, une fois pour les 11 importeurs et leurs jumelles),
    `ensure_local_input` (URL matérialisée), et les deux lots `-i` qui copient une ligne serveur
    (converter, anonymizer — un APPEL, pas une règle). ⚠ Pas encore câblés : l'upload direct
    depuis le poste (aucune source dans WAMA : il ne sert que la dédup par empreinte) et le lot
    `-i` du gabarit GÉNÉRÉ (`views_gen`). Une app qui écrirait sa provenance elle-même rouvrirait
    les graphies divergentes que ce dépôt vient de fermer ailleurs.

⚠ UN ÉCHEC D'ENREGISTREMENT NE FAIT JAMAIS ÉCHOUER UN IMPORT. La provenance est une
    information SUR le geste, pas le geste : perdre la trace est regrettable, perdre le fichier
    de l'utilisateur ne l'est pas. Même règle que la copie `-o` de `BATCH_FORMAT` (« une copie
    qui échoue ne fait PAS échouer le job »).
"""
import hashlib
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

#: Taille de lecture pour l'empreinte — un fichier média se compte en Go, on ne le charge pas.
_BLOC = 1024 * 1024

#: Au-delà, on n'empreinte pas : lire 8 Go depuis un montage SMB pour une trace coûterait plus
#: que ce que la trace rapporte. L'absence d'empreinte est un FAIT enregistré, pas un échec —
#: `sha256` vide veut dire « non calculée », jamais « fichier vide ».
SEUIL_EMPREINTE_OCTETS = 512 * 1024 * 1024


#: Empreintes déjà lues, gardées tant que le fichier n'a pas changé (brique `FileCache`). Mesuré
#: le 2026-10-13 : la bande des process ré-empreintait les sorties de chaque card à chaque
#: affichage (péremption, `output_fingerprint`) — 1,2 s sur les pages de l'anonymizer et du
#: composer, à lire des fichiers entiers sur /mnt/d.
_DIGESTS = None


def _digest(p, limite):
    if not p.is_file() or p.stat().st_size > limite:
        return ''
    h = hashlib.sha256()
    with p.open('rb') as fh:
        for bloc in iter(lambda: fh.read(_BLOC), b''):
            h.update(bloc)
    return h.hexdigest()


def sha256_of(chemin, *, limite=SEUIL_EMPREINTE_OCTETS):
    """Empreinte d'un fichier, ou `''` s'il est trop gros / illisible. Ne lève jamais. Un
    fichier inchangé (date de modification, taille) n'est pas relu."""
    global _DIGESTS
    try:
        p = Path(chemin)
        if _DIGESTS is None:
            from wama.common.file_cache import FileCache
            _DIGESTS = FileCache()
        return _DIGESTS.get(p, lambda q: _digest(q, limite), key=(str(p), limite))
    except Exception:
        return ''


def fresh_sha256(path) -> str:
    """Empreinte relue sur le disque, sans cache ni seuil : pour le geste qu'on ne défait pas (effacer
    une copie, `light_inputs`). Un fichier illisible LÈVE : il ne vaut aucun autre fichier illisible."""
    h = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(_BLOC), b''):
            h.update(block)
    return h.hexdigest()


def _git_blob_digest(p):
    if not p.is_file():
        return ''
    h = hashlib.sha1(b'blob %d\0' % p.stat().st_size)
    with p.open('rb') as fh:
        for bloc in iter(lambda: fh.read(_BLOC), b''):
            h.update(bloc)
    return h.hexdigest()


def git_blob_sha1(path) -> str:
    """Identifiant git d'un fichier — `sha1("blob <taille>\\0" + contenu)`, l'empreinte que le Hub
    publie (`blob_id`) pour un fichier stocké hors LFS (2026-11-05, vérification des
    installations). Le pendant de `sha256_of` : même lecture par blocs, même cache, sans plafond
    (un fichier hors LFS est petit) ; `''` si illisible, jamais d'exception."""
    global _DIGESTS
    try:
        p = Path(path)
        if _DIGESTS is None:
            from wama.common.file_cache import FileCache
            _DIGESTS = FileCache()
        return _DIGESTS.get(p, _git_blob_digest, key=('git-blob', str(p)))
    except Exception:
        return ''


def record_provenance(instance, field, *, kind, ref='', original_name='',
                      source_path=None, user=None):
    """Enregistre d'où vient `instance.<field>`. Remplace la trace existante, ne l'empile pas.

    Args:
        instance : l'élément porteur de l'entrée (une card d'app).
        field    : nom du `FileField` — avec `object_type`/`object_id`, c'est exactement
                   l'adresse que `safe_delete_file` manipule déjà.
        kind     : l'un de `InputProvenance.KIND_CHOICES`.
        ref      : adresse de la SOURCE dans le vocabulaire de son `kind`.
        source_path : si donné, sert à calculer taille et empreinte (jamais obligatoire).
    Returns:
        L'objet `InputProvenance`, ou `None` si l'enregistrement a échoué (jamais d'exception).
    """
    try:
        from wama.common.models import InputProvenance

        proprietaire = user or getattr(instance, 'user', None)
        if proprietaire is None:
            return None
        # Un fichier du SAS venu d'une adresse la transmet à TOUTE card qui en sort, quel que soit
        # le site qui écrit (« Envoyer vers », une ligne de lot, le gabarit généré, la copie
        # d'entrée) : la règle vit ici, chez l'écrivain, pas dans chaque appelant (2026-12-16 —
        # quatre sites écrivaient encore `temp` + le chemin du sas, et effaçaient l'adresse).
        if kind == 'temp' and ref:
            remembered = designated_origin(ref)
            if remembered[0] == 'url':
                kind, ref, original_name = remembered[0], remembered[1], remembered[2] or original_name

        taille, empreinte = 0, ''
        if source_path:
            try:
                taille = Path(source_path).stat().st_size
            except Exception:
                taille = 0
            empreinte = sha256_of(source_path)

        obj, _ = InputProvenance.objects.update_or_create(
            app=instance._meta.app_label,
            object_type=type(instance).__name__,
            object_id=instance.pk,
            field=field,
            defaults={
                'kind': kind,
                'ref': ref or '',
                'original_name': original_name or (Path(source_path).name if source_path else ''),
                'sha256': empreinte,
                'size': taille,
                'user': proprietaire,
            },
        )
        sync_input_lineage(instance, user=proprietaire)
        return obj
    except Exception as exc:                       # cf. l'avertissement en tête de module
        logger.debug("record_provenance ignoré (%s.%s) : %s",
                     type(instance).__name__, field, exc)
        return None


def forget_provenance(instance, field, *, ranks: bool = False) -> int:
    """Oublie la trace de `instance.<field>` : son entrée est REMPLACÉE par un fichier sans source
    dans WAMA (un téléversement, D21) — une trace restée là désignerait encore l'ancien, et
    l'effacement « copies comprises » retrouverait une card qui ne porte plus ce fichier
    (`share_removal.copies_by_others`). Le pendant de `record_provenance`, à la même adresse.
    `ranks` : aussi les entrées suivantes d'un port de la table commune (`<jeton>:<rang>`,
    `port_fields.port_provenance_field`). Rend combien ; ne lève jamais (restes du 2026-12-25)."""
    try:
        from django.db.models import Q

        from wama.common.models import InputProvenance
        where = Q(field=field) | Q(field__startswith=f'{field}:') if ranks else Q(field=field)
        n = InputProvenance.objects.filter(
            where, app=instance._meta.app_label, object_type=type(instance).__name__,
            object_id=instance.pk).delete()[0]
        sync_input_lineage(instance)
        return n
    except Exception as exc:                       # cf. l'avertissement en tête de module
        logger.warning("forget_provenance ignoré (%s.%s) : %s", type(instance).__name__, field, exc)
        return 0


def forget_all(instance) -> int:
    """La card part : ses traces partent avec elle (`queue_duplication.forget_traces`, 2026-12-26) — une
    trace restée là nommait encore une card retirée. Ses liens, eux, partent par `lineage.forget`."""
    from wama.common.models import InputProvenance
    return InputProvenance.objects.filter(app=instance._meta.app_label, object_type=type(instance).__name__,
                                          object_id=instance.pk).delete()[0]


def removed_cards_traces():
    """Les traces dont l'élément n'existe PLUS — celles des cards retirées avant le 2026-12-26 (depuis,
    une card emporte les siennes : `forget_all`). Elles disent d'où venait l'entrée d'une card disparue :
    ni une mesure, ni une évaluation, ni un résultat. Personne ne les lit plus que pour les écarter, et
    le gestionnaire de fichiers les comptait encore comme des copies (`file_references.usage`).
    Un élément dont le MODÈLE n'est pas installé ici (une jumelle retirée) n'est pas jugé."""
    from django.apps import apps

    from wama.common.models import InputProvenance
    gone = []
    kinds = InputProvenance.objects.order_by().values_list('app', 'object_type').distinct()
    for app, object_type in kinds:
        try:
            model = apps.get_model(app, object_type)
        except LookupError:
            continue
        rows = dict(InputProvenance.objects.filter(app=app, object_type=object_type)
                    .values_list('pk', 'object_id'))
        alive = {str(pk) for pk in model._default_manager.filter(pk__in=set(rows.values()))
                 .values_list('pk', flat=True)}
        gone += [pk for pk, object_id in rows.items() if str(object_id) not in alive]
    return InputProvenance.objects.filter(pk__in=gone)


def forget_removed_cards(backup) -> int:
    """Efface `removed_cards_traces`, chaque ligne copiée d'abord dans le fichier `backup` (JSON de
    Django, `manage.py loaddata` les remettrait). Rend combien ; sans copie écrite, rien ne part. La copie
    nomme des fichiers et des comptes : jamais dans le dépôt, qui est public (`ValueError`)."""
    from pathlib import Path

    from django.conf import settings
    from django.core import serializers
    from django.db import transaction
    if Path(settings.BASE_DIR).resolve() in Path(backup).resolve().parents:
        raise ValueError(f'{backup} : la copie va hors du dépôt, qui est public.')
    with transaction.atomic():
        rows = removed_cards_traces()
        pks = list(rows.values_list('pk', flat=True))
        with open(backup, 'x', encoding='utf-8') as out:          # jamais par-dessus une copie d'avant
            serializers.serialize('json', rows.order_by('pk'), stream=out)
        return rows.model.objects.filter(pk__in=pks).delete()[0]


def is_own_result(instance, path) -> bool:
    """`path` est-il un RÉSULTAT que cette card déclare (`send_to.sorties_de`) ? Un résultat n'a pas de
    provenance : ce qui l'a produit, c'est sa card."""
    from wama.common.services.send_to import sorties_de
    from wama.common.utils.detail_registry import DetailRegistry
    surface = DetailRegistry.surface_of(type(instance))
    return bool(surface) and str(path or '').replace('\\', '/') in sorties_de(surface, instance)


def is_own_file(instance, path) -> bool:
    """`path` est-il à cette card — son résultat (`is_own_result`), ou un fichier qu'elle PORTE et qui vit
    dans son domicile (`owns_file` : son entrée) ? Il n'est pas sa propre source (2026-12-27)."""
    from wama.common.utils.file_references import card_files
    from wama.common.utils.queue_duplication import owns_file
    rel = str(path or '').replace('\\', '/')
    return is_own_result(instance, rel) or (
        owns_file(instance, rel) and rel in {name for _field, name in card_files(instance)})


def input_origins(instance) -> list:
    """Les traces de cette card qui nomment la source d'une ENTRÉE. `record_origin` en écrivait aussi, à
    tort, sur la card d'où partait le fichier envoyé — son résultat (jusqu'au 2026-12-26) ou son entrée
    (jusqu'au 2026-12-27) : elles n'en sont pas."""
    from wama.common.models import InputProvenance
    return [row for row in InputProvenance.objects.filter(
        app=instance._meta.app_label, object_type=type(instance).__name__,
        object_id=instance.pk).exclude(ref='') if row.kind != 'app' or not is_own_file(instance, row.ref)]


def sync_input_lineage(instance, user=None, *, card_of=None) -> None:
    """La FILIATION des entrées (`ROUTE §10.7.17`, marche ② — 2026-12-26) : les liens « entrée » de
    la card sont EXACTEMENT les sources de ses traces, une par adresse (`lineage.replace_sources`) ; une
    trace remplacée ou oubliée emporte son lien. Le geste est celui de la trace (`input.<kind>`), d'où
    la vue de filiation dit « téléchargé depuis », « copié du dossier connecté »… Le fichier d'une app
    nomme aussi la CARD dont il est le résultat (« Envoyer vers », le nœud d'amont du Studio, marche ③) ;
    pas pour une card découpée d'une autre, que son propre lien relie déjà. `card_of(chemin, compte)` : la
    recherche de cette card, quand l'appelant la partage entre plusieurs. Ne lève jamais."""
    try:
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        rows = [(row.ref, row.kind) for row in input_origins(instance)]
        owner = user or getattr(instance, 'user', None)
        cut = getattr(instance, 'derived_from_id', None) is not None
        lineage.replace_sources(instance, LineageLink.RELATION_INPUT,
                                {(ref, f'input.{kind}') for ref, kind in rows}, user=owner,
                                card_of=lambda ref, gesture: (card_of or lineage.card_of_output)(ref, owner)
                                if gesture == 'input.app' and not cut else None)
    except Exception as exc:                       # cf. l'avertissement en tête de module
        logger.debug('sync_input_lineage ignoré (%s#%s) : %s', type(instance).__name__,
                     getattr(instance, 'pk', None), exc)


def ref_for(source_path):
    """Adresse d'une source : son chemin relatif à `MEDIA_ROOT` s'il y vit, sinon son chemin brut.

    Une seule règle de calcul, partagée par les deux moitiés de la brique — `copy_into_app_input`
    quand elle connaît déjà l'instance, et `record_import` quand l'instance naît après la copie.
    Deux calculs divergeraient, et l'index inverse cesserait de retrouver ses sources.
    """
    try:
        from django.conf import settings
        rel = Path(source_path).resolve().relative_to(Path(settings.MEDIA_ROOT).resolve())
        return str(rel).replace('\\', '/')
    except Exception:
        return str(source_path)


def record_import(instance, field, source_path, *, kind='temp'):
    """La moitié complémentaire de `copy_into_app_input`, pour le motif « copier PUIS créer ».

    Les importeurs du gestionnaire de fichiers copient d'abord et créent l'élément ensuite :
    l'instance n'existe pas encore au moment de la copie, donc la brique ne peut pas enregistrer
    seule. Cet appelant-ci n'ajoute AUCUNE logique — il dérive `ref` par la même fonction et
    délègue. Répéter l'APPEL dans chaque importeur est acceptable (c'est ce que fait déjà
    `safe_delete_file`) ; répéter la RÈGLE ne le serait pas.
    """
    return record_provenance(instance, field, kind=kind, ref=ref_for(source_path),
                             original_name=Path(source_path).name, source_path=source_path)


def record_origin(copy_path, *, kind, ref, source_path=None):
    """La provenance de TOUTES les cards qui portent cette copie, retrouvées par son chemin.

    Pour les appelants qui ne tiennent pas l'élément : le répartiteur « Envoyer vers » ne reçoit
    de ses importeurs que le chemin de la copie (`result['path']`). Plutôt que de répéter l'appel
    dans chacun des importeurs — 1 sur 11 le faisait (2026-09-22) —, il l'enregistre ici une fois
    pour tous, jumelles comprises. Aucune logique propre : l'index des références directes
    retrouve les cards, `record_provenance` écrit. Ne lève jamais ; rend le nombre de traces.

    Un fichier POINTÉ (la copie EST la source) est aussi porté par la card d'où il part — son résultat ou
    son entrée : elle n'en vient pas, elle ne reçoit pas de trace (2026-12-26 — elle se disait issue
    d'elle-même ; pour une entrée, 2026-12-27 — l'envoi EFFAÇAIT la vraie origine, une adresse par ex.).
    """
    try:
        from django.apps import apps as django_apps
        from wama.common.utils.file_references import direct_references
        written = 0
        ref_is_path = str(ref or '').replace('\\', '/') == str(copy_path or '').replace('\\', '/')
        for r in direct_references(copy_path):
            instance = django_apps.get_model(r['label']).objects.filter(pk=r['pk']).first()
            own = instance is not None and ref_is_path and is_own_file(instance, copy_path)
            if instance is not None and not own and record_provenance(
                    instance, r['field'], kind=kind, ref=ref,
                    original_name=Path(source_path).name if source_path else '',
                    source_path=source_path) is not None:
                written += 1
        return written
    except Exception as exc:                       # cf. l'avertissement en tête de module
        logger.debug("record_origin ignoré (%s) : %s", copy_path, exc)
        return 0


def kind_of(media_path) -> str:
    """La nature d'une source désignée par son chemin dans le gestionnaire de fichiers.

    `mounts/<id>/…` → `mount` ; `users/<u>/temp/…` → `temp` ; `users/<u>/media_library/…` →
    `asset` ; tout autre chemin sous `MEDIA_ROOT` est le fichier d'une app (l'entrée ou la sortie
    d'une autre card : « Envoyer vers » chaîne describer → imager → enhancer) → `app`.
    """
    p = str(media_path or '').replace('\\', '/')
    if p.startswith('mounts/'):
        return 'mount'
    parts = p.split('/')
    if len(parts) > 2 and parts[0] == 'users':
        if parts[2] == 'temp':
            return 'temp'
        if parts[2] == 'media_library':
            return 'asset'
    return 'app'


def designated_origin(media_path):
    """`(kind, ref, original_name)` de l'origine d'un fichier DÉSIGNÉ par son chemin : là où il vit
    (`kind_of`, le chemin pour adresse) — sauf un fichier du SAS qui se souvient d'où il vient (une
    adresse téléchargée par `source_ingest.download_to_user`, provenance gardée sur son `UserFile`) :
    la card qui le désigne hérite de cette adresse, comme celle qui l'a reçue directement
    (`ensure_local_input`). `original_name` vaut '' quand rien de plus juste n'est connu.

    POURQUOI (2026-12-15, décision de Fabien « oui pour la provenance ») : l'élément que l'assistant
    créait depuis une adresse ne gardait que le chemin du sas, quand la card garde l'adresse.
    Le lien du fichier avec la card ne change pas : le retrait et le déplacement se lisent sur les
    références DIRECTES (`file_references.direct_references`), jamais sur cette trace."""
    rel = str(media_path or '').replace('\\', '/')
    kind = kind_of(rel)
    if kind == 'temp':
        try:
            from wama.filemanager.models import UserFile
            held = UserFile.objects.filter(file=rel).order_by('-pk').first()
            row = provenance_of(held, 'file') if held is not None else None
            if row is not None and row.kind == 'url':
                return row.kind, row.ref, row.original_name
        except Exception as exc:                   # cf. l'avertissement en tête de module
            logger.debug("designated_origin ignoré (%s) : %s", rel, exc)
    return kind, rel, ''


def provenance_of(instance, field):
    """La provenance d'une entrée, ou `None`. Ne lève jamais."""
    try:
        from wama.common.models import InputProvenance
        return InputProvenance.objects.filter(
            app=instance._meta.app_label, object_type=type(instance).__name__, object_id=instance.pk,
            field=field).first()
    except Exception:
        return None


def copy_provenance(source, copy, *, fields=None):
    """La copie d'une card partage les fichiers de la première : elle en garde l'origine, champ par
    champ, là où elle désigne encore le MÊME fichier (2026-12-02). `fields` : ces entrées seules. Ne lève jamais."""
    try:
        from wama.common.models import InputProvenance

        def named(card, field):
            value = getattr(card, field, None)
            return getattr(value, 'name', value) or ''
        for row in InputProvenance.objects.filter(
                app=source._meta.app_label, object_type=type(source).__name__, object_id=source.pk,
                **({} if fields is None else {'field__in': fields})):
            if hasattr(copy, row.field) and named(copy, row.field) != named(source, row.field):
                continue
            InputProvenance.objects.get_or_create(
                app=row.app, object_type=row.object_type, object_id=copy.pk, field=row.field,
                defaults={name: getattr(row, name) for name in
                          ('kind', 'ref', 'original_name', 'sha256', 'size', 'user_id')})
        sync_input_lineage(copy)
    except Exception as exc:
        logger.debug('copy_provenance ignoré (%s#%s) : %s', type(source).__name__, source.pk, exc)


def referenced_by(kind, ref):
    """L'INDEX INVERSE — quelles entrées de cards désignent cette source ?

    C'est la question que le gestionnaire de fichiers doit poser AVANT de supprimer, et elle
    n'avait aucune réponse jusqu'ici. Elle lève la seule objection qui tenait encore contre le
    pointage (`§8.7` (a) : « supprimer l'original casse la card ») — non pas en empêchant la
    suppression, mais en la rendant INFORMÉE : on conserve la card et on dit à l'utilisateur
    que sa source a disparu (décision Fabien, 2026-09-11).
    """
    try:
        from wama.common.models import InputProvenance
        return list(InputProvenance.objects.filter(kind=kind, ref=ref)
                    .order_by('app', 'object_type', 'object_id'))
    except Exception:
        return []


def same_source(kind, ref, user):
    """Une copie de cette même source existe-t-elle déjà pour cet utilisateur ?

    La base de la DÉDUPLICATION par provenance (« même source, même copie »). Mesuré le
    2026-09-11 : chaîner describer → imager → enhancer par « Envoyer vers » produit aujourd'hui
    TROIS copies des mêmes octets. Rend la provenance la plus ancienne, ou `None`.

    ⚠ Ne déduplique RIEN par elle-même : elle RÉPOND. Le choix de réutiliser la copie
    existante appartient à l'appelant, parce qu'il dépend du régime (une card en cours de
    traitement ne doit pas voir son entrée partagée sous ses pieds).
    """
    try:
        from wama.common.models import InputProvenance
        return (InputProvenance.objects.filter(kind=kind, ref=ref, user=user)
                .order_by('created_at').first())
    except Exception:
        return None
