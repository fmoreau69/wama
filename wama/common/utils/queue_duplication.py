"""
WAMA — Common utilities for queue item duplication and safe file deletion.

Usage across apps
-----------------
1. In the app's delete / clear_all views (a card is REMOVED):
       from wama.common.utils.queue_duplication import release_card_files
       release_card_files(instance)             # never deletes: every file the card holds is
                                                # released, the user is warned and deletes it
                                                # explicitly (2026-09-30)
   It reads the card's declarations (its FileFields, its declared path lists);
   `release_card_file(instance, 'audio')` is the same gesture for ONE field.
   `safe_delete_file` is kept for a card REPLACING its own result (relaunch).

2. In the app's duplicate view:
       from wama.common.utils.queue_duplication import duplicate_instance
       new = duplicate_instance(
           instance,
           reset_fields={'status': 'PENDING', 'progress': 0, 'task_id': ''},
           clear_fields=['output_file', 'result_text'],
       )

Design notes
------------
- Files are NEVER copied when duplicating ONE'S OWN card. Both rows point to the same relative
  path. A card RECEIVED through a share (`duplicate_instance(for_user=…)`) is the exception: its
  copy belongs to the requester, so its files are copied to them (2026-10-01).
- safe_delete_file() destroys a file only if it is the card's OWN file (`owns_file`: it lives
  in the app's home for the card's owner) AND no other row still uses it
  (`is_shared_elsewhere`). A file the card only references is never destroyed; a file still
  used by a duplicate is kept.
- duplicate_instance() fetches a fresh DB copy of the row to avoid mutating the
  caller's in-memory object.
"""
import logging

logger = logging.getLogger(__name__)


def _owner_id(instance):
    """Propriétaire de la card : `user` direct, ou porté par une relation (`session`, `batch`).
    `None` si aucun — et alors rien n'est détruit (cf. `owns_file`). Les deux relations sont
    celles que le parc emploie réellement (`tests_media_paths._chemin_simule` mesure la
    première) ; en ajouter une par précaution serait deviner."""
    owner = getattr(instance, 'user_id', None)
    for relation in ('session', 'batch'):
        if owner is not None:
            break
        owner = getattr(getattr(instance, relation, None), 'user_id', None)
    return owner


def owns_file(instance, file_name: str) -> bool:
    """Le fichier vit-il dans le DOMICILE de l'app de cette card (`users/<uid>/<app>/…`) ?

    ⚠ La règle « supprimer une card ne détruit jamais un fichier HORS de chez l'app » est née le
    31/08 pour le seul converter (et, par le générateur, pour les jumelles). Mesuré le 2026-09-22
    sur tout le parc : les 10 autres apps détruisaient un fichier qu'elles ne faisaient que
    RÉFÉRENCER — perte réelle pour les deux pointeurs vivants (`text_file` du synthesizer quand on
    importe un fichier déjà sur le serveur, `audio_input` de l'avatarizer par un lot `-i`) :
    effacer la card effaçait l'original dans le temp de l'utilisateur. La règle vit désormais ICI,
    une fois, pour toutes les apps. Le domicile vient de `app_media_dir` — jamais recomposé.
    """
    owner = _owner_id(instance)
    return owner is not None and home_owner(instance, file_name) == owner


def home_owner(instance, file_name: str):
    """L'identifiant du compte chez qui vit `file_name`, dans l'app de `instance` ; None hors de chez l'app. La version
    d'une personne (`services/forks.py`) désigne les fichiers de l'originale, rangés chez SON propriétaire."""
    from wama.common.utils.media_paths import app_media_dir
    name = str(file_name or '').replace('\\', '/')
    owner = next((part for part in name.split('/') if part.isdigit()), None)
    if owner is None or not name.startswith(app_media_dir(instance._meta.app_label, int(owner), '')):
        return None
    return int(owner)


def safe_delete_file(instance, field_name: str) -> bool:
    """
    ⚠ Depuis le 2026-09-30, RÉSERVÉ au REMPLACEMENT d'un fichier par SA card (l'ancien rendu
    qu'une relance régénère, un fichier de travail interne d'une tâche). Une card qu'on RETIRE
    ne supprime plus ses fichiers : elle les LIBÈRE (`release_card_file`), l'utilisateur est
    prévenu et la suppression reste un geste explicite (décision de Fabien).

    Delete a FileField's physical file only if it is the card's OWN file and no other row
    still uses it.

    Two rules, both required:
      * OWNERSHIP — the file lives in the app's home for the card's owner (`owns_file`). A file
        the card only REFERENCES (the user's temp, the media library, a mount) is never
        destroyed: deleting the card removes the link, not the original.
      * SHARING — no other row references the same path, IN ANY MODEL (`is_shared_elsewhere`,
        widened on 2026-09-23). `duplicate_instance` shares files by contract, and so does an
        input designated across apps: deleting one holder must never break another.

    Args:
        instance:   The model instance that is about to be deleted from the DB.
        field_name: The name of the FileField attribute (e.g. 'audio', 'input_file').

    Returns:
        True  — file was deleted.
        False — file was kept (not the app's own file, still shared, empty field, or the
                deletion failed).
    """
    field = getattr(instance, field_name, None)
    if field is None or not field.name:
        return False

    file_name = field.name          # relative path stored in the DB column
    if not owns_file(instance, file_name):
        release_card_file(instance, field_name)      # celui d'une originale partie : libéré pour son propriétaire
        return False
    if is_shared_elsewhere(instance, field_name, file_name):
        return False
    try:
        from wama.common.services.light_inputs import drop_pointer
        if drop_pointer(file_name):          # une entrée pointée : seul son lien part, avec sa ligne
            return True
        field.delete(save=False)
        _drop_playback_copy(file_name)
        return True
    except Exception:
        return False


def _drop_playback_copy(file_name: str) -> None:
    """L'original part : sa copie de LECTURE aussi (`video_compat`, 2026-10-06). Ne lève jamais."""
    try:
        from wama.common.utils.video_compat import drop_playback_copy
        drop_playback_copy(file_name)
    except Exception:
        pass


def release_card_file(instance, field_name: str) -> bool:
    """Une card que l'utilisateur RETIRE (supprimer, tout effacer, lot) LIBÈRE son fichier : il
    reste sur le disque, l'utilisateur en est prévenu, et c'est LUI qui le supprime s'il le veut
    (décision de Fabien, 2026-09-30 — `common/services/released_files.py`).

    Mêmes deux règles que `safe_delete_file`, qui décident si le fichier DEVIENT orphelin :
      * il vit chez l'app (`home_owner`), et c'est à qui il appartient qu'il est annoncé : la dernière version
        d'une card retirée libère le fichier de l'ORIGINALE pour le propriétaire de celle-ci — un fichier qu'elle ne faisait que RÉFÉRENCER
        (temp, médiathèque, montage) reste à sa place et n'est pas signalé : il a son propre maître ;
      * aucune autre ligne, d'aucun modèle, ne le porte (`is_shared_elsewhere`).
    Rend `True` si le fichier vient d'être libéré (noté, à annoncer), `False` sinon. Ne lève jamais.
    """
    field = getattr(instance, field_name, None)
    if field is None or not field.name:
        return False
    file_name = field.name
    try:
        if home_owner(instance, file_name) is None or is_shared_elsewhere(instance, field_name, file_name):
            return False
        return _note_released(instance, field_name, file_name)
    except Exception:
        return False


def _note_released(instance, field_name: str, file_name: str) -> bool:
    """Note le fichier comme libéré par cette card (qui, quand, d'où) ; le fichier n'est pas touché."""
    from django.contrib.auth import get_user_model
    from wama.common.services.released_files import release_path
    owner = home_owner(instance, file_name) or _owner_id(instance)
    user = get_user_model().objects.filter(pk=owner).first() if owner else None
    return release_path(file_name, user, card=instance,
                        origin=f'{instance._meta.label}#{instance.pk} · {field_name}') is not None


def removal_parts_of(instance) -> list:
    """Les lignes qu'un retrait emporte AVEC `instance` et qui portent leurs propres fichiers — ce que son
    modèle DÉCLARE (`removal_parts` : les caméras d'une session du Lab, 2026-12-27) ; [] pour une card."""
    declared = getattr(instance, 'removal_parts', None)
    return list(declared()) if callable(declared) else []


def release_card_files(instance) -> int:
    """Le retrait à l'échelle de la CARD : elle libère TOUT ce qu'elle porte, lu de ses
    déclarations — jamais d'une liste de champs écrite dans la vue (2026-10-01).

      * chacun de ses `FileField` (`release_card_file`) — la même énumération que l'aperçu de la
        confirmation (`released_files.freed_by`) et que la purge de rétention : ce que le geste libère de
        plus que son aperçu est à quelqu'un d'autre, et c'est à lui qu'il est annoncé ;
      * chaque entrée de ses LISTES DE CHEMINS déclarées (`file_references.listed_paths`), sous
        les deux mêmes règles : elle vit chez l'app de la card, et aucun champ fichier du dépôt
        ne la désigne.

    Né du reste que la décision D34 laissait : les images de l'imager (`generated_images`, une
    liste et non un `FileField`) étaient EFFACÉES à la main au retrait de la card, sans règle de
    propriété ni de partage, alors que sa vidéo était libérée. Rend le nombre de fichiers libérés.
    Ne lève jamais.
    """
    from django.db import models as dj_models
    from wama.common.utils.file_references import listed_paths
    released = sum(release_card_files(part) for part in removal_parts_of(instance))
    for f in instance._meta.concrete_fields:
        if isinstance(f, dj_models.FileField) and release_card_file(instance, f.name):
            released += 1
    try:
        for field_name, file_name in listed_paths(instance):
            if release_held_file(instance, file_name, holder=instance, holder_field=field_name,
                                 origin=field_name):
                released += 1
    except Exception:
        pass
    # … et les fichiers de ses ports sans colonne, gardés dans la table commune des entrées
    # (`port_fields`, `ElementInput`, 2026-11-25) — sous la même règle, puis les lignes oubliées.
    from wama.common.utils.port_fields import release_inputs
    released += release_inputs(instance)
    # Son FICHIER DE TRAVAIL (ce que ses process ajoutés ont rangé, `function_process`) est libéré
    # comme ses fichiers : annoncé, jamais effacé en silence.
    from wama.common.services import function_process
    if function_process.release_work_file(instance):
        released += 1
    forget_traces(instance)
    return released


def forget_traces(instance) -> None:
    """Ce qu'une card emporte avec elle et qui n'est PAS un fichier — par son retrait
    (`release_card_files`) comme par la purge de rétention (`retention.purge_element`) : ses LIGNES
    D'EXÉCUTION (ROUTE §10.6 4.1 — une ligne dont l'élément n'existe plus ne serait plus jamais lue),
    ce qu'elle AJOUTAIT à son pipeline (`card_pipelines`, ROUTE §10.6 3.2bis marche 2) et ses VERSIONS
    (2026-12-02 : elles portent le contenu de ses résultats), comme les PROPOSITIONS faites sur son
    texte (2026-12-04) et les PISTES de ses réglages (2026-12-06), ses PARTAGES (2026-12-23 :
    accords et rangement chez ses destinataires, `sharing.forget`), et ce qui la dit ISSUE d'autre chose
    (2026-12-26 : ses traces de provenance et ses liens de filiation ; ceux dont elle est la SOURCE
    restent, ils disent d'où viennent les autres). Ne lève jamais.
    Une ligne effacée SANS son geste (un compte supprimé, un script, le témoin d'un essai) les emporte aussi :
    `follow_deletions`, 2026-12-27 — 6 195 traces de cards retirées attendaient en base, et il en naissait encore."""
    instance._traces_forgotten = True
    from wama.common.services import (card_history, card_pipelines, process_runs, revisions,
                                      setting_tracks, sharing, text_proposals)
    for forget in (process_runs.forget, card_pipelines.forget, revisions.forget, text_proposals.forget,
                   setting_tracks.forget, card_history.forget, sharing.forget, _forget_origins):
        process_runs.safely(forget, instance)


def _gone_without_its_gesture(sender, instance, **_kwargs) -> None:
    """Le geste a déjà tout oublié (`_traces_forgotten`) : la ligne qu'il efface ensuite ne le refait pas."""
    if not getattr(instance, '_traces_forgotten', False):
        forget_traces(instance)


def _lot_gone_without_its_gesture(sender, instance, **_kwargs) -> None:
    if not getattr(instance, '_states_forgotten', False):
        instance.forget_states()


def follow_deletions(model) -> None:
    """Tout élément de `model` effacé, et tout lot, emporte ce que WAMA en retient ailleurs. Appelé quand la
    surface se déclare — `PreviewRegistry.register`, et `journal.enregistrer_source` pour un monde sans
    inspecteur (une session du Lab) : une app neuve ou une jumelle est suivie sans rien inscrire de plus."""
    from django.db.models.signals import post_delete

    from wama.common.utils.batch_common import batch_model_for
    lot = batch_model_for(model)
    from wama.common.services.protection import follow_removals
    for followed in filter(None, (model, lot)):
        follow_removals(followed)
    post_delete.connect(_gone_without_its_gesture, sender=model, dispatch_uid=f'card_gone_{model._meta.label}')
    if lot is not None and hasattr(lot, 'forget_states'):
        post_delete.connect(_lot_gone_without_its_gesture, sender=lot, dispatch_uid=f'lot_gone_{lot._meta.label}')


def _forget_origins(instance) -> None:
    from wama.common.services import lineage
    from wama.common.utils import provenance
    provenance.forget_all(instance)
    lineage.forget(instance)


def _note_birth(copy, source, relation, user) -> None:
    from wama.common.services import lineage
    lineage.card_born(copy, source, relation=relation, user=user)


def release_held_file(instance, file_name: str, *, holder, holder_field: str, origin: str) -> bool:
    """LIBÈRE un fichier que la card `instance` porte AILLEURS que dans un de ses `FileField` — une
    entrée d'une liste de chemins déclarée (le porteur est la card elle-même), une ligne de la table
    commune des entrées (`ElementInput`, son champ `file`). La règle de tout retrait : le fichier
    vit chez l'app (`home_owner`), et aucune AUTRE ligne du dépôt ne le désigne — le porteur
    lui-même ne se compte pas. Noté comme libéré, jamais effacé. Rend `True` s'il vient d'être
    libéré ; ne lève jamais."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    try:
        return bool(file_name and home_owner(instance, file_name) is not None
                    and not is_referenced_elsewhere(file_name, label=holder._meta.label,
                                                    pk=holder.pk, field=holder_field)
                    and _note_released(instance, origin, file_name))
    except Exception:
        return False


def is_shared_elsewhere(instance, field_name: str, file_name: str) -> bool:
    """Une AUTRE ligne désigne-t-elle ce fichier — DANS N'IMPORTE QUEL MODÈLE ?

    La moitié PARTAGE de `safe_delete_file`, nommée à part le 2026-09-22 à la demande de
    l'instance qui remplace les voix SYSTÈME : un `SystemAsset` n'a pas de propriétaire, donc la
    règle de propriété ne s'y applique pas — mais celle du partage, si. Un appelant hors card
    emploie CETTE fonction, jamais `safe_delete_file`, dont la règle de propriété refuserait tout
    fichier sans propriétaire.

    ⚠⚠ **ÉLARGIE LE 2026-09-23** : elle ne regardait que le MÊME modèle et le MÊME champ. Cela
    suffisait tant que le partage venait de « Dupliquer » (une card copiée dans sa propre app) ;
    mesuré sur les données réelles, le partage ENTRE apps existe déjà — trois jobs du converter
    désignent un fichier rangé chez l'anonymizer, et la voix de la médiathèque partage son fichier
    avec la voix clonée du synthesizer. La garde locale les tenait pour non partagés : supprimer la
    dernière card de l'app propriétaire détruisait le fichier d'une autre app. *Une garde qui ne
    regarde que sa propre famille ne voit pas le partage qui compte.* Le balayage global vit dans
    `file_references.is_referenced_elsewhere` ; la vérification LOCALE reste tentée d'abord, parce
    qu'elle répond en une requête dans le cas le plus fréquent (une duplication).
    """
    local = (type(instance).objects
             .filter(**{field_name: file_name})
             .exclude(pk=instance.pk)
             .exists())
    if local:
        return True
    from wama.common.utils.file_references import is_referenced_elsewhere
    return is_referenced_elsewhere(file_name, label=instance._meta.label,
                                   pk=instance.pk, field=field_name)


#: Le dossier, à côté d'un résultat, où se range un fichier mis de côté (`set_aside_shared`) — celui des
#: copies de versions d'avant le 2026-12-21 (`revisions.KEPT_FOLDER`), qui les lit toujours.
SET_ASIDE_FOLDER = 'revisions'


def bring_home(card, field_names=None, *, copied=None, shared=False, home_of=None) -> dict:
    """Les fichiers que la card désigne CHEZ UN AUTRE (la version d'une personne, `services/forks.py`), copiés chez elle ;
    elle seule les désigne là, l'originale garde les siens. Trois moments où pointer ne suffit plus : un passage va
    RÉÉCRIRE ces sorties (`field_names`, le squelette), l'originale est effacée sans ses versions
    (`share_removal.erase`), ou elle reprend la version d'un autre (`fork_review.take_back`, `home_of` : ceux de ce compte). `shared` : sa propre sortie aussi, quand une autre ligne la désigne — le process de sortie
    repart du fichier et en écrit un autre, il lui en faut un à lui. `copied` : `{(compte, chemin): copie}`, partagé entre les cards d'un même geste.
    Rend `{ancien: nouveau}` ; LÈVE si une copie échoue — continuer écrirait sur le fichier d'un autre."""
    import os
    from wama.common.services.light_inputs import read_path
    from django.db import transaction
    from wama.common.utils.file_references import card_files, is_referenced_elsewhere, repoint_card
    from wama.common.utils.media_paths import copies_undone_on_failure, copy_into_app_input, in_user_home
    from wama.common.utils.port_fields import input_rows
    fresh, owner, app = type(card)._base_manager.get(pk=card.pk), _owner_id(card), card._meta.app_label
    names = [(field, rel) for field, rel in card_files(fresh) if field_names is None or field in field_names]
    if field_names is None:
        names += [('', row.file.name) for row in input_rows(fresh) if row.file]
    copied, moved = {} if copied is None else copied, {}
    with copies_undone_on_failure(), transaction.atomic():
        for field, rel in names:
            rel = rel.replace('\\', '/')
            if owner is None or rel in moved or not os.path.isfile(read_path(rel)):
                continue
            theirs = (rel.startswith('users/') and not in_user_home(rel, owner)     # son app, sa médiathèque, son temp
                      and (home_of is None or in_user_home(rel, home_of)))
            if not theirs and not (shared and is_referenced_elsewhere(rel, label=card._meta.label, pk=card.pk, field=field)):
                continue
            if (owner, rel) not in copied:
                _path, copied[(owner, rel)] = copy_into_app_input(
                    read_path(rel), app, owner, subfolder=copy_subfolder(rel, app))
            repoint_card(card, rel, copied[(owner, rel)], fields=field_names)
            moved[rel] = copied[(owner, rel)]
            if theirs:
                release_held_file(card, rel, holder=card, holder_field='', origin='version')   # l'originale déjà partie
    return moved


def set_aside_shared(instance, field_names) -> dict:
    """Avant qu'un passage RÉÉCRIVE les sorties `field_names` de sa card : chaque fichier de sortie que la
    card possède et qu'une AUTRE ligne désigne encore — une version gardée (`kept_outputs`), une card qui l'a
    reçu en entrée (« Envoyer vers »), une ligne de process — est DÉPLACÉ à côté de lui (`revisions/`), et
    tous ses liens le suivent (`file_references.repoint`, la card comprise). Rien n'est copié : le passage
    écrit un NOUVEAU fichier sous le nom d'origine, et ce qui pointait l'ancien contenu le pointe toujours.

    La règle de Fabien du 2026-12-21 : *un fichier n'est jamais copié ; un fichier de sortie est un
    nouveau fichier ; il n'est pointé que lorsque la card est partagée, envoyée dans une autre app, ou
    gardée en version.* Un pointeur n'a de sens que si le fichier pointé ne change plus — c'est ce que
    garantit ce geste, en UN lieu (le squelette, avant chaque étape), quelle que soit la façon dont la
    glu écrit sa sortie. Sans lui, une glu qui écrit à un nom fixe (la mise en page du Writer) réécrivait
    sous la version, et sous la card qui avait reçu ce fichier.

    Un fichier que la card ne possède pas (une entrée, un fichier d'autrui) n'est jamais déplacé.
    Rend `{ancien chemin: nouveau chemin}` (relatifs à MEDIA_ROOT). Best-effort : un fichier qui ne se
    déplace pas reste où il est, et le dit au journal."""
    import os
    import posixpath

    from django.conf import settings
    from django.core.files.storage import default_storage
    from django.db.models import FileField

    from wama.common.utils.file_references import listed_paths, repoint
    names = set(field_names or ())
    fresh = type(instance)._base_manager.filter(pk=instance.pk).first() if names else None
    if fresh is None:
        return {}
    files = [(f.name, getattr(getattr(fresh, f.name, None), 'name', '') or '')
             for f in fresh._meta.concrete_fields if f.name in names and isinstance(f, FileField)]
    files += [(name, rel) for name, rel in listed_paths(fresh) if name in names]
    moved = {}
    for field, rel in files:
        rel = rel.replace('\\', '/')
        if not rel or rel in moved or not owns_file(fresh, rel):
            continue
        source = os.path.join(settings.MEDIA_ROOT, rel)
        if not os.path.isfile(source) or not is_shared_elsewhere(fresh, field, rel):
            continue
        folder, name = posixpath.split(rel)
        target = default_storage.get_available_name(posixpath.join(folder, SET_ASIDE_FOLDER, name))
        try:
            os.makedirs(os.path.dirname(os.path.join(settings.MEDIA_ROOT, target)), exist_ok=True)
            os.replace(source, os.path.join(settings.MEDIA_ROOT, target))
        except OSError as exc:
            logger.warning("[set_aside] %s non mis de côté (%s) : le passage peut le réécrire", rel, exc)
            continue
        repoint(rel, target)
        moved[rel] = target
    return moved


def drop_replaced(instance, file_name: str, field: str) -> bool:
    """Un RÉSULTAT que la card vient de lâcher parce qu'un autre l'a remplacé — le sien, ou celui de l'originale que sa
    version désignait (`services/fork_follow.py`) — et que plus aucune ligne ne désigne : il part, comme l'ancien rendu
    qu'une relance régénère (`safe_delete_file`). Chez une app seulement, jamais ailleurs. Rend vrai s'il est parti."""
    import os
    from django.conf import settings
    from wama.common.utils.file_references import is_referenced_elsewhere
    if not file_name or home_owner(instance, file_name) is None or is_referenced_elsewhere(
            file_name, label=instance._meta.label, pk=instance.pk, field=field):
        return False
    try:
        os.remove(os.path.join(settings.MEDIA_ROOT, file_name))
    except OSError:
        return False
    _drop_playback_copy(file_name)
    return True


def delete_file_unless_shared(instance, field_name: str) -> bool:
    """Suppression VOULUE du fichier d'un objet — mais jamais s'il en reste un porteur.

    Pour les gestes où l'utilisateur supprime délibérément l'objet ET ses octets : une voix ou un
    asset de sa médiathèque, une ligne de son index de fichiers. La règle de PROPRIÉTÉ de
    `safe_delete_file` n'y a pas de sens (l'asset n'appartient pas à une app), celle du PARTAGE, si
    — et c'est elle qui manquait : mesuré le 2026-09-23, supprimer la voix de la médiathèque
    effaçait le fichier que la voix clonée du synthesizer désigne encore.

    Rend `True` si le fichier a été supprimé, `False` s'il a été gardé (partagé, champ vide, ou
    échec). Ne lève jamais.
    """
    field = getattr(instance, field_name, None)
    if field is None or not field.name:
        return False
    if is_shared_elsewhere(instance, field_name, field.name):
        return False
    file_name = field.name
    try:
        field.delete(save=False)
        _drop_playback_copy(file_name)
        return True
    except Exception:
        return False


def is_received(instance, user) -> bool:
    """La card appartient-elle à QUELQU'UN D'AUTRE que `user` (une card qu'on lui a partagée) ?"""
    owner = _owner_id(instance)
    return owner is not None and getattr(user, 'pk', None) is not None and owner != user.pk


def duplicate_instance(instance, reset_fields=None, clear_fields=None, *, for_user=None, relation='',
                       with_results=False):
    """
    Create a new DB row that shares the same input file(s) as the original.

    Files are NOT copied. The new row gets the same FileField path as the original.
    Use release_card_file() in the delete view of the app: a file still shared with a
    duplicate stays untouched, and is released only when its last referencing row goes.

    ``for_user`` (2026-10-01, `WAMA_COLLABORATION §3bis` — « dupliquer une card reçue ») : quand
    la card appartient à quelqu'un d'autre, la copie devient l'objet de ``for_user`` — elle lui
    appartient, elle est privée, elle sort du lot du propriétaire, et chacun de ses fichiers est
    COPIÉ chez lui (règle accordée par Fabien : *après le geste, la card ne désigne plus que des
    fichiers de son propriétaire* — le propriétaire peut supprimer les siens sans casser la copie).
    Sa propre card : comportement inchangé (fichiers PARTAGÉS, pas recopiés).

    Args:
        instance:     Source model instance. Not mutated.
        reset_fields: dict {field_name: value} applied to the new row.
                      Typical: {'status': 'PENDING', 'progress': 0, 'task_id': ''}
        clear_fields: list of field names to blank/nullify on the new row.
                      FileFields and nullable fields → None if null=True, else ''.
                      Use for output files and result/text fields that must start empty.
        for_user:     who asks for the copy (None = the owner, as before).
        relation:     what the new card is to `instance` in the LINEAGE when the gesture says it better
                      than « a copy » (`LineageLink.RELATION_EXTRACT`) ; a card cut out of another
                      (`derived_from`) says it by its role (`lineage.card_born`).
        with_results: the new card keeps what the source RENDERED (`services/forks.py`).

    The own version of a person in « Modification » (`RELATION_FORK`) POINTS at the received card's files instead
    of copying them (2026-12-21's rule) ; an input only the owner's connected folder holds is still copied.

    Returns:
        The new, saved model instance.
    """
    model_class = type(instance)
    received = for_user is not None and is_received(instance, for_user)
    if received:
        # L'entrée que seul le dossier connecté du propriétaire garde se copie de là ; illisible, la copie
        # désignerait son fichier : elle ne naît pas, en disant pourquoi (2026-12-04).
        from wama.common.services.light_inputs import require_readable
        require_readable(instance)

    # Fetch a clean copy from the DB so we don't mutate the caller's in-memory object
    obj = model_class.objects.get(pk=instance.pk)
    obj.pk = None
    obj._state.adding = True
    if received:
        _make_own(obj, for_user)

    if reset_fields:
        for field_name, value in reset_fields.items():
            setattr(obj, field_name, value)

    if clear_fields:
        for field_name in clear_fields:
            try:
                field_meta = obj._meta.get_field(field_name)
                if getattr(field_meta, 'null', False):
                    setattr(obj, field_name, None)
                else:
                    setattr(obj, field_name, '')
            except Exception:
                # Field not found or unexpected type — best effort
                try:
                    setattr(obj, field_name, None)
                except Exception:
                    pass

    # La copie d'une VARIATION en est une nouvelle, à son rôle (D-c, 2026-12-09) — pour toute copie,
    # celle d'un lot comprise (2026-12-26 : seul le ⧉ d'une card le faisait).
    if hasattr(obj, 'derived_role') and 'derived_role' not in (reset_fields or {}):
        from wama.common.utils.derived_cards import copy_role
        obj.derived_role = copy_role(obj)

    # Les fichiers d'ORIGINE gardés par la brique de sortie (`NativeOutputsMixin`) sont ceux du
    # résultat de la card source : une copie repart sans résultat, donc sans eux — pour toute app
    # qui hérite le champ, sans une ligne par app.
    from wama.common.utils.output_formats import NATIVE_FIELD
    if hasattr(obj, NATIVE_FIELD) and not with_results:
        setattr(obj, NATIVE_FIELD, [])
    # De même les fichiers de RÉVISION gardés (`KeptOutputsMixin`, 2026-10-13) : les révisions
    # sont celles de la card source, la copie n'en a aucune.
    from wama.common.services.revisions import KEPT_FIELD
    if hasattr(obj, KEPT_FIELD):
        setattr(obj, KEPT_FIELD, [])
    # Et ce que ses PROCESS ont écrit (`AppPipeline.produced_fields`, 2026-10-21) : la copie n'a
    # aucune ligne d'exécution, elle rejoue tout. Elle garde ce que l'utilisateur a DONNÉ — le
    # partage des fichiers ci-dessus reste le contrat —, jamais un résultat de la source. Les
    # vues le recopiaient dans `clear_fields`, en deux exemplaires par app, et en oubliaient.
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = None if with_results else pipeline_of(obj)
    if pipeline is not None:
        source = model_class.objects.get(pk=instance.pk)
        declared = {f.name: f for f in obj._meta.concrete_fields}
        for field_name in pipeline.produced_fields(source):
            if field_name in declared:
                setattr(obj, field_name, None if declared[field_name].null else '')

    obj.save()
    # Elle dit de quelle card elle est née (la FILIATION, `ROUTE §10.7.17` marche ③).
    from wama.common.services.process_runs import safely
    from wama.common.models import LineageLink
    born = (obj, instance, relation, for_user or getattr(obj, 'user', None))
    if relation == LineageLink.RELATION_FORK:
        _note_birth(*born)               # c'est ce lien qui en fait une version : sans lui, elle ne naît pas
    else:
        safely(_note_birth, *born)
    pointed = received and relation == LineageLink.RELATION_FORK
    if received:
        _copy_files_to(obj, for_user, only=_not_in_media if pointed else None)
    if pointed or not received:
        from wama.common.utils.provenance import copy_provenance
        copy_provenance(instance, obj)
    # Ses entrées gardées hors colonne (table commune, `port_fields`, 2026-11-25) : le MÊME fichier,
    # partagé comme une colonne — recopié chez son nouveau propriétaire pour une card reçue.
    from wama.common.utils.port_fields import copy_inputs
    copy_inputs(instance, obj, own_files=_not_in_media if pointed else received)
    # La copie porte le MÊME pipeline : ce que la card source y ajoutait (`card_pipelines`, ROUTE
    # §10.6 3.2bis marche 2) — le pipeline, pas ses résultats : elle n'a aucune ligne d'exécution.
    from wama.common.services import card_pipelines
    card_pipelines.copy(instance, obj)
    # … et les MÊMES pistes de réglages (2026-12-06, `ROUTE §10.7.15`) : ses images clés.
    from wama.common.services import card_history, setting_tracks
    setting_tracks.copy(instance, obj)
    # … et le MÊME historique de gestes (2026-12-09, `WAMA_COLLABORATION §7.0bis`) : on défait sur
    # la copie ce qu'on aurait défait sur la source — ses pistes et leurs gestes vont ensemble.
    card_history.copy(instance, obj)
    return obj


def _make_own(obj, user):
    """La copie d'une card reçue devient l'objet de `user` : propriétaire, visibilité privée, et
    hors du lot du propriétaire d'origine (une FK directe vers un lot est vidée — l'app la range
    ensuite comme une card neuve). Elle quitte aussi la FAMILLE de l'original (2026-12-26) : la copie
    d'une piste reçue désignait la card d'un autre compte ; son rôle reste, comme quand sa source part."""
    from django.db import models as dj_models
    from wama.common.utils.batch_common import batch_model_for
    for name, value in (('user', user), ('visibility', 'private'), ('scope_org_unit', None),
                        ('scope_project', None), ('derived_from', None)):
        if any(f.name == name for f in obj._meta.concrete_fields):
            setattr(obj, name, value)
    batch_model = batch_model_for(type(obj))
    for f in obj._meta.concrete_fields:
        if (isinstance(f, dj_models.ForeignKey) and batch_model is not None
                and f.related_model is batch_model and f.null):
            setattr(obj, f.name, None)


def _not_in_media(rel: str) -> bool:
    """Ce fichier ne vit-il que dans le dossier connecté de son propriétaire (`light_inputs`) ? Le désigner
    ferait dépendre la card d'un dossier que son nouveau propriétaire ne tient pas."""
    import os
    from django.conf import settings
    from wama.common.services.light_inputs import is_linked
    return is_linked(rel) or not os.path.isfile(os.path.join(settings.MEDIA_ROOT, rel))


def _copy_files_to(obj, user, only=None):
    """Chaque fichier que la copie désigne est COPIÉ chez `user` (dossier d'entrée de l'app), et la
    copie le désigne là. La provenance (`kind='app'`) garde l'adresse de l'original. `only` : ne copier que
    les fichiers dont cette fonction dit vrai, les autres restant désignés où ils sont."""
    import os
    from django.conf import settings
    from django.db import models as dj_models
    from wama.common.services.light_inputs import read_path
    from wama.common.utils.media_paths import copy_into_app_input
    changed = []
    for f in obj._meta.concrete_fields:
        if not isinstance(f, dj_models.FileField):
            continue
        name = getattr(getattr(obj, f.name, None), 'name', '') or ''
        source = read_path(name) if name else ''        # l'entrée d'une card déposée : dans son dossier
        if not name or not os.path.isfile(source) or (only is not None and not only(name)):
            continue
        try:
            _dest, rel = copy_into_app_input(source, obj._meta.app_label, user.pk,
                                             for_instance=obj, field=f.name,
                                             provenance_kind='app', provenance_ref=name)
        except Exception as exc:  # pragma: no cover — la copie reste utilisable sans ce fichier
            logger.warning('[duplicate] copie de %s pour %s impossible : %s', name, user, exc)
            continue
        setattr(obj, f.name, rel)
        changed.append(f.name)
    # Les LISTES de chemins déclarées (2026-10-02 — ex. les images d'une génération de l'imager) :
    # chaque fichier listé est copié à la même place relative chez `user`, et seule l'ENTRÉE de la
    # liste de la copie change (`relocated_list`) — l'original garde la sienne.
    from wama.common.utils.file_references import listed_paths, relocated_list
    mapping = {}
    for field, rel in listed_paths(obj):
        source = os.path.join(settings.MEDIA_ROOT, rel)
        if rel in mapping.get(field, {}) or not os.path.isfile(source) or (only is not None and not only(rel)):
            continue
        try:
            _dest, new = copy_into_app_input(source, obj._meta.app_label, user.pk,
                                             subfolder=copy_subfolder(rel, obj._meta.app_label))
        except Exception as exc:  # pragma: no cover
            logger.warning('[duplicate] copie de %s pour %s impossible : %s', rel, user, exc)
            continue
        mapping.setdefault(field, {})[rel] = new
    for field, moves in mapping.items():
        setattr(obj, field, relocated_list(getattr(obj, field), moves))
        changed.append(field)
    if changed:
        obj.save(update_fields=changed)


def copy_subfolder(rel: str, app: str) -> str:
    """Le sous-dossier d'app où COPIER `rel` chez un autre propriétaire : sa place relative dans le
    domicile de l'app (`users/<uid>/<app>/<sous-dossier>/…`) quand il y vit — une image de sortie
    reste une sortie —, sinon `input` (un fichier désigné du temp ou de la médiathèque)."""
    import re
    from wama.common.utils.media_paths import app_media_dir
    # La FORME du domicile vient d'`app_media_dir`, jamais recomposée ici : on la lit sur un gabarit.
    pattern = (re.escape(app_media_dir('XAPPX', 'XUIDX', 'XSUBX'))
               .replace('XAPPX', re.escape(app)).replace('XUIDX', r'\d+').replace('XSUBX', '(.+)'))
    m = re.match(rf'^{pattern}/[^/]+$', rel.replace('\\', '/'))
    return m.group(1) if m else 'input'
