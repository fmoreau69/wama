"""
Rétention des médias — purge automatique au-delà de la durée qui vaut pour le compte : son choix, ou
celle qu'un administrateur lui impose, préavis écoulé (`accounts.limits`, qui porte la règle).

Déclaratif + introspection : on enregistre seulement le modèle (et d'éventuels champs de chemins JSON) ;
les **FileField/ImageField sont découverts automatiquement** et EFFACÉS via `safe_delete_file`
(propriété + partage respectés : un fichier qu'une autre card porte encore reste). Puis
l'enregistrement est supprimé. Fail-safe, idempotent.

⚠ LA RÉTENTION EFFACE, et c'est voulu (Fabien, 2026-10-01) : *« si l'utilisateur applique une
période de rétention qui n'est pas nulle, c'est qu'il souhaite la suppression des fichiers au bout
de la durée qu'il indique. Il n'est pas question de retirer ce fonctionnement. »* La durée choisie
EST le consentement, et le pré-avis (J-N) prévient. Du 2026-09-30 au 2026-10-01 la purge LIBÉRAIT
au lieu d'effacer (`78479ed9`) — une lecture trop large de la décision D34, qui ne visait que le
retrait d'une card par l'utilisateur. Une rétention INFINIE (aucune durée) ne purge rien : c'est
là que `released_files` prévient des fichiers inutilisés.

Pré-avis : `upcoming_expirations(days)` liste ce qui expirera bientôt (pour notifier — câblage séparé).
"""
import logging
import os

from django.apps import apps as django_apps
from django.db import models
from django.utils import timezone

logger = logging.getLogger(__name__)

# Modèles soumis à rétention. Défauts : date='created_at', user='user'. `path_lists` = champs
# contenant une liste de chemins de fichiers hors FileField (ex. imager.generated_images).
# `pin` (optionnel) = champ booléen d'épinglage/favori : les enregistrements épinglés sont EXEMPTÉS
# de la purge. (Aucun modèle n'a de champ pin pour l'instant ; ajouter ex. 'pin': 'is_pinned'.)
#
# ⚠ Les DIX apps de file y sont depuis le 2026-10-02 (D9, décision de Fabien) : cinq en étaient
# absentes (anonymizer, avatarizer, converter, describer, reader) — pour elles, la durée choisie
# au profil ne valait rien, sans que rien ne le dise. `anonymizer.Media` date sa ligne par
# `uploaded_at` (il n'a pas de `created_at`).
RETENTION_MODELS = [
    # `native_outputs` : les fichiers d'origine gardés par la brique de sortie
    # (`common.models.NativeOutputsMixin`) — une app qui hérite le champ le déclare ICI.
    {'model': 'imager.ImageGeneration', 'path_lists': ['generated_images', 'native_outputs']},
    {'model': 'enhancer.Enhancement', 'path_lists': ['native_outputs']},
    {'model': 'enhancer.AudioEnhancement', 'path_lists': ['native_outputs']},
    # `kept_outputs` : les versions gardées de la partition (`KeptOutputsMixin`, 2026-10-15).
    {'model': 'composer.ComposerGeneration', 'path_lists': ['native_outputs', 'kept_outputs']},
    # Les versions gardées de la partition lue par le Reader (2026-11-08).
    {'model': 'reader.ReadingItem', 'path_lists': ['kept_outputs']},
    {'model': 'synthesizer.VoiceSynthesis', 'path_lists': ['native_outputs']},
    {'model': 'transcriber.Transcript'},
    {'model': 'anonymizer.Media', 'date': 'uploaded_at', 'path_lists': ['native_outputs']},
    {'model': 'avatarizer.AvatarJob', 'path_lists': ['native_outputs']},
    {'model': 'converter.ConversionJob'},
    {'model': 'describer.Description'},
]


def register_retention_model(label: str, *, path_lists=(), date: str = None, user: str = None):
    """Déclare `label` à la rétention depuis le `ready()` de SON app — la forme d'une app GÉNÉRÉE,
    dont le substrat ne connaît pas le nom (« le registre ne connaît jamais ses producteurs »,
    `AGENTS.md`). Idempotent : une 2ᵉ déclaration complète les `path_lists` de la 1ʳᵉ. La liste
    ci-dessus reste celle des dix apps réelles.

    Né le 2026-10-13 avec les fichiers de révision gardés (`KeptOutputsMixin`) : une liste de
    chemins n'est vue du retrait d'une card, de la purge et de l'index des références que DÉCLARÉE
    ici (`file_references.path_list_fields`)."""
    entry = next((e for e in RETENTION_MODELS if e['model'] == label), None)
    if entry is None:
        entry = {'model': label}
        if date:
            entry['date'] = date
        if user:
            entry['user'] = user
        RETENTION_MODELS.append(entry)
    lists = list(entry.get('path_lists') or [])
    lists += [name for name in path_lists if name not in lists]
    if lists:
        entry['path_lists'] = lists
    return entry


def _delete_path(rel):
    """Efface un fichier relatif à MEDIA_ROOT et oublie sa note de fichier libéré. Fail-safe."""
    from django.conf import settings
    from wama.common.models import ReleasedFile
    try:
        from wama.common.services.light_inputs import drop_pointer
        if drop_pointer(rel):                # une entrée pointée : son lien, jamais le fichier où il mène
            return
        path = os.path.join(settings.MEDIA_ROOT, rel)
        if os.path.isfile(path):
            os.remove(path)
        ReleasedFile.objects.filter(path=rel).delete()
    except Exception as e:  # pragma: no cover
        logger.debug("retention: suppression %s a échoué : %s", rel, e)


def purge_element(obj):
    """EFFACE une card et tout ce qu'elle porte — ses champs fichier, ses listes de chemins, les
    fichiers de ses ports dans la table commune des entrées et leurs lignes —, sous la règle de
    propriété et de partage (`owns_file`, `is_referenced_elsewhere`) : jamais un fichier qu'elle ne
    faisait que DÉSIGNER (médiathèque, temp de l'utilisateur), jamais un fichier qu'une autre ligne
    porte. Le geste d'une purge (la rétention), pas d'un retrait : rien n'est annoncé à libérer.
    Public depuis le 2026-11-29 (ex-`_purge_instance`) : le harnais des gestes nocturnes
    (`ui_smoke`) efface par lui les cards que ses scénarios laissent — il les effaçait par
    `QuerySet.delete()` et des `unlink` à la main, sans la règle de propriété et sans la table."""
    from wama.common.utils.file_references import is_referenced_elsewhere, listed_paths
    from wama.common.utils.queue_duplication import forget_traces, owns_file, release_held_file, safe_delete_file
    # 1) FileField/ImageField découverts automatiquement → EFFACÉS (propriété + partage respectés).
    for f in obj._meta.fields:
        if isinstance(f, models.FileField):  # ImageField hérite de FileField
            try:
                if getattr(obj, f.name):
                    safe_delete_file(obj, f.name)
            except Exception as e:  # pragma: no cover
                logger.debug("retention: suppression %s.%s a échoué : %s", obj, f.name, e)
    # 2) Champs de chemins (listes JSON) → seulement ce qui vit CHEZ l'app (`owns_file`, la même
    #    règle que pour les FileField) et que rien d'autre ne porte. Jusqu'au 2026-09-22 ces listes
    #    étaient effacées sans aucune règle : un chemin référencé hors du domicile de l'app y
    #    passait comme le reste. Les entrées se lisent par `file_references.listed_paths`, comme
    #    au retrait d'une card (`queue_duplication.release_card_files`) — une lecture, deux gestes.
    #    L'index des références lit les listes (2026-10-02) : l'élément purgé s'EXCLUT lui-même,
    #    sans quoi sa propre liste le ferait passer pour encore utilisé.
    #    Le fichier d'une originale partie, que la dernière version désignait, est LIBÉRÉ pour son propriétaire
    #    (`release_held_file`, 2026-12-28 ; `safe_delete_file` le fait pour les champs).
    for field, rel in listed_paths(obj):
        if not owns_file(obj, rel):
            release_held_file(obj, rel, holder=obj, holder_field=field, origin=field)
        elif not is_referenced_elsewhere(
                rel, label=obj._meta.label, pk=obj.pk, field=field):
            _delete_path(rel)
    # 2bis) Les fichiers de ses ports SANS colonne (table commune des entrées, `port_fields`,
    #    2026-11-25) — même règle (la ligne qui le porte ne se compte pas), puis les lignes : la
    #    purge efface la card sans passer par son retrait (`release_card_files`).
    from wama.common.utils.port_fields import input_rows
    for row in input_rows(obj):
        rel = row.file.name
        if rel and not owns_file(obj, rel):
            release_held_file(obj, rel, holder=row, holder_field='file', origin='file')
        elif rel and not is_referenced_elsewhere(
                rel, label=row._meta.label, pk=row.pk, field='file'):
            _delete_path(rel)
        row.delete()
    # 3) Ses traces (lignes d'exécution, ajouts de pipeline, versions), puis l'enregistrement.
    forget_traces(obj)
    obj.delete()


def _retentions(key, future=False):
    """{user_id: jours} des comptes à durée FINIE pour cette limite — celle qui efface aujourd'hui,
    ou (`future`) celle qui vaudra au bout du préavis d'une règle imposée."""
    from wama.accounts import limits
    return limits.by_user(key, limits.effective if future else limits.applied)


def _users_with_retention():
    """{user_id: jours} de la rétention des cards et de leurs fichiers."""
    from wama.accounts.limits import MEDIA_DAYS
    return _retentions(MEDIA_DAYS)


def _notice_window(now, days_ahead, current, future):
    """`(depuis, jusqu'à)` des dates de ce qui sera supprimé d'ici `days_ahead` jours : pas déjà
    expiré (`depuis` None : rien ne l'est aujourd'hui), expiré à ce terme sous la durée à venir."""
    since = now - timezone.timedelta(days=current) if current else None
    return since, now - timezone.timedelta(days=future) + timezone.timedelta(days=days_ahead)


def _relinquished_instead(obj, summary) -> bool:
    """L'élément est PARTAGÉ : son propriétaire s'en dessaisit au lieu de l'effacer
    (`card_transfer.relinquish_element`, le geste de la 🗑) — ou il reste, quand il ne peut changer
    de main. Vrai si la purge ne doit PAS l'effacer ; compté dans `summary['relinquished']` /
    `summary['kept_shared']`."""
    from wama.common.services.card_transfer import relinquish_element
    from wama.common.services.sharing import RefusDePartage
    try:
        report = relinquish_element(obj)
    except RefusDePartage as refusal:
        logger.info("retention: %s #%s partagé, gardé (%s)", obj._meta.label, obj.pk, refusal)
        summary['kept_shared'] = summary.get('kept_shared', 0) + 1
        return True
    if report is None:
        return False
    summary['relinquished'] = summary.get('relinquished', 0) + (0 if report.get('already') else 1)
    return True


def purge_expired_media(dry_run=False):
    """
    Purge les médias expirés de tous les modèles enregistrés, par utilisateur (selon sa rétention).
    Retourne {'deleted': n, 'by_model': {...}, 'users': k, 'dry_run': bool}.
    """
    retentions = _users_with_retention()
    summary = {'deleted': 0, 'by_model': {}, 'users': len(retentions), 'dry_run': dry_run}
    if not retentions:
        return summary

    now = timezone.now()
    for entry in RETENTION_MODELS:
        try:
            Model = django_apps.get_model(entry['model'])
        except Exception:
            continue
        date_field = entry.get('date', 'created_at')
        user_field = entry.get('user', 'user')
        pin_field = entry.get('pin')
        count = 0
        for user_id, days in retentions.items():
            cutoff = now - timezone.timedelta(days=days)
            qs = Model.objects.filter(**{f'{user_field}_id': user_id, f'{date_field}__lt': cutoff})
            if pin_field:  # exempter les éléments épinglés/favoris
                qs = qs.exclude(**{pin_field: True})
            if dry_run:
                count += qs.count()
                continue
            for obj in list(qs):
                try:
                    # Un élément PARTAGÉ ne s'efface pas à l'échéance de son propriétaire (2026-12-23,
                    # marche M2 de `WAMA_COLLABORATION §4.8` : « la purge de rétention suit la même
                    # règle ») : il s'en DESSAISIT, comme par sa 🗑 — l'élément vit chez ceux qui l'ont
                    # reçu. Ce qui ne peut changer de main (une personne qu'il porte, un traitement en
                    # cours) reste, et se retentera à la passe suivante.
                    if _relinquished_instead(obj, summary):
                        continue
                    purge_element(obj)
                    count += 1
                except Exception as e:  # pragma: no cover
                    logger.warning("retention: échec purge %s #%s : %s", entry['model'], obj.pk, e)
        if count:
            summary['by_model'][entry['model']] = count
            summary['deleted'] += count
    return summary


def retention_days_by_user():
    """{user_id: jours} de tous les utilisateurs à rétention FINIE (règle imposée comprise) — lu une
    fois par passe par ceux qui traitent tous les utilisateurs (`released_files`)."""
    return _users_with_retention()


def retention_days_for(user):
    """Rétention d'un utilisateur, en jours (règle imposée comprise) ; 0 = aucune."""
    from wama.accounts.limits import MEDIA_DAYS, by_user
    return by_user(MEDIA_DAYS, only=user).get(getattr(user, 'pk', None), 0)


#: Les lignes lues au plus par modèle quand on MONTRE ce qui va expirer au calendrier
#: (`expirations_for`, une page) — le préavis, lui, compte et nomme tout (`_announced`).
EXPIRATIONS_READ_MAX = 1000


def expirations_for(user, start, end):
    """Médias de `user` qui EXPIRENT dans `[start, end)` : `[{app, model, id, expires_at}]`.

    Même règle que la purge (`date + rétention`, épinglés exemptés) — c'est ce qui les rend
    affichables au calendrier sans deuxième définition de l'expiration (2026-09-28). Pendant le
    préavis d'une durée imposée, c'est elle qui se montre : rien n'expire avant qu'elle ne s'applique.
    Une card PARTAGÉE y figure : à cette date, elle est cédée au lieu d'être supprimée — ou reste
    chez son propriétaire quand elle ne peut changer de main (`_relinquished_instead`) ; le PRÉAVIS,
    qui annonce une suppression, la laisse de côté (`_announced`). Au plus `EXPIRATIONS_READ_MAX`
    éléments par modèle : une page de calendrier ne montre pas davantage ; le préavis compte tout.
    """
    from wama.accounts.limits import MEDIA_DAYS, effective, starts
    days, begins = retention_days_for(user), None
    announced = starts(user, MEDIA_DAYS)
    if announced and effective(user, MEDIA_DAYS) != days:
        days, begins = effective(user, MEDIA_DAYS), announced
    if not days or (begins and begins >= end):
        return []
    delta = timezone.timedelta(days=days)
    # Ce qui a déjà passé la durée à venir part le jour où elle s'applique.
    since = None if begins and start <= begins < end else start - delta
    until = end - delta
    out = []
    for entry in RETENTION_MODELS:
        try:
            Model = django_apps.get_model(entry['model'])
        except Exception:
            continue
        date_field = entry.get('date', 'created_at')
        qs = Model.objects.filter(**{
            f"{entry.get('user', 'user')}_id": user.pk, f'{date_field}__lt': until,
            **({f'{date_field}__gte': since} if since else {}),
        })
        if entry.get('pin'):
            qs = qs.exclude(**{entry['pin']: True})
        for pk, created in qs.values_list('pk', date_field)[:EXPIRATIONS_READ_MAX]:
            out.append({'app': Model._meta.app_label, 'model': entry['model'], 'id': pk,
                        'expires_at': max(created + delta, begins) if begins else created + delta})
    return out


# ── Le DOSSIER TEMPORAIRE (`users/<id>/temp`) — le second réglage (2026-10-02, D9) ───────────────
#
# Décision de Fabien : deux réglages au profil, pas trois — les cards et leurs fichiers (ci-dessus),
# et le dossier temporaire (ici) ; la médiathèque n'a PAS de durée. Défaut 0 = illimité : le temp
# sert aussi de rangement personnel (médias de test, de présentation). Ce que la purge respecte :
#   - un fichier qu'une card ou un asset DÉSIGNE (`file_references.is_referenced_elsewhere`, listes de
#     chemins comprises) n'est jamais supprimé — le pointage (D23) rend ce cas courant ;
#   - l'âge est celui de la DERNIÈRE MODIFICATION du fichier (un fichier remplacé repart à zéro) ;
#   - le pré-avis (J-N) prévient avant, comme pour les cards.

def _temp_retentions(future=False):
    """{user_id: jours} des utilisateurs dont le dossier temporaire a une durée."""
    from wama.accounts.limits import TEMP_DAYS
    return _retentions(TEMP_DAYS, future)


def _temp_files(user_id):
    """[(chemin absolu, chemin relatif à MEDIA_ROOT, date de modification)] du temp d'un utilisateur."""
    from pathlib import Path
    from django.conf import settings
    root = Path(settings.MEDIA_ROOT) / f'users/{user_id}/temp'
    if not root.is_dir():
        return []
    from datetime import datetime
    from datetime import timezone as dt_timezone
    out = []
    for path in root.rglob('*'):
        if path.is_file():
            rel = path.relative_to(settings.MEDIA_ROOT).as_posix()
            out.append((path, rel, datetime.fromtimestamp(path.stat().st_mtime, tz=dt_timezone.utc)))
    return out


def _expiring_temp(user_id, cutoff):
    """Les fichiers du temp modifiés avant `cutoff` et que RIEN ne désigne."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    return [(path, rel) for path, rel, mtime in _temp_files(user_id)
            if mtime < cutoff and not is_referenced_elsewhere(rel)]


def purge_expired_temp(dry_run=False):
    """Supprime, pour chaque utilisateur à durée finie, les fichiers de son dossier temporaire plus
    vieux que cette durée et que rien ne désigne. Rend {'deleted', 'users', 'dry_run'}."""
    retentions = _temp_retentions()
    summary = {'deleted': 0, 'users': len(retentions), 'dry_run': dry_run}
    now = timezone.now()
    for user_id, days in retentions.items():
        for _path, rel in _expiring_temp(user_id, now - timezone.timedelta(days=days)):
            if not dry_run:
                _delete_path(rel)
            summary['deleted'] += 1
    return summary


def _announced_temp(user_id, since, until) -> list:
    """Les fichiers du temp de `user_id` que le préavis ANNONCE : datés dans `[since, until)`
    (`_notice_window`) et qu'aucune card n'utilise — la lecture du compte
    (`upcoming_temp_expirations`) et de leurs documents du RAG (`expiring_rag_documents`)."""
    from wama.common.utils.file_references import is_referenced_elsewhere
    return [rel for _path, rel, mtime in _temp_files(user_id)
            if (since is None or since <= mtime) and mtime < until
            and not is_referenced_elsewhere(rel)]


def upcoming_temp_expirations(days_ahead):
    """{user_id: n} des fichiers du temp qui seront supprimés dans <= days_ahead jours (pré-avis)."""
    out = {}
    now = timezone.now()
    current = _temp_retentions()
    for user_id, days in _temp_retentions(future=True).items():
        since, until = _notice_window(now, days_ahead, current.get(user_id), days)
        n = len(_announced_temp(user_id, since, until))
        if n:
            out[user_id] = n
    return out


def _announced(Model, entry, user_id, since, until, count=False):
    """Les éléments de `Model` que la purge SUPPRIMERA pour `user_id` et que le préavis annonce :
    datés dans `[since, until)` (`_notice_window`), sans les épinglées (exemptées comme à la purge,
    `purge_expired_media` — aucun modèle n'en déclare encore) ni les cards PARTAGÉES, que la purge
    cède au lieu de les supprimer (`_relinquished_instead` ; `card_transfer.ceded_on_removal`, la
    même décision lue avant). UNE lecture pour le compte du préavis (`upcoming_expirations`,
    `count=True` : un nombre) et pour ses documents du RAG (`expiring_rag_documents`, la liste).
    Sans plafond (2026-12-25 — il lisait au plus 1 000 éléments par modèle, et un compte qui en
    avait davantage s'entendait annoncer 1 000) : seuls ceux qui PEUVENT se céder
    (`card_transfer.maybe_ceded_ids`, une lecture groupée) se décident un à un, le reste se compte."""
    from wama.common.services.card_transfer import ceded_on_removal, maybe_ceded_ids
    date_field = entry.get('date', 'created_at')
    qs = Model.objects.filter(**{
        f"{entry.get('user', 'user')}_id": user_id, f'{date_field}__lt': until,
        **({f'{date_field}__gte': since} if since else {}),
    })
    if entry.get('pin'):
        qs = qs.exclude(**{entry['pin']: True})
    ceded = {obj.pk for obj in qs.filter(pk__in=maybe_ceded_ids(qs, user_id)) if ceded_on_removal(obj)}
    if count:
        return qs.count() - len(ceded)
    return list(qs.exclude(pk__in=ceded))


def upcoming_expirations(days_ahead):
    """
    {user_id: [(model_label, count), ...]} des médias expirant dans <= days_ahead jours.
    Pour pré-avis email (câblage notification séparé).
    """
    from wama.accounts.limits import MEDIA_DAYS
    current, coming = _users_with_retention(), _retentions(MEDIA_DAYS, future=True)
    now = timezone.now()
    out = {}
    for entry in RETENTION_MODELS:
        try:
            Model = django_apps.get_model(entry['model'])
        except Exception:
            continue
        for user_id, days in coming.items():
            since, until = _notice_window(now, days_ahead, current.get(user_id), days)
            n = _announced(Model, entry, user_id, since, until, count=True)
            if n:
                out.setdefault(user_id, []).append((entry['model'], n))
    return out


def expiring_rag_documents(user, days_ahead) -> list:
    """Les documents du RAG de `user` tirés de ce que la rétention supprimera d'ici `days_ahead`
    jours — ses cards (et les fichiers qu'elles libèrent) et les fichiers de son dossier temporaire,
    dans la fenêtre du préavis. Q2 de `WAMA_MEMORY §7ter` (décision de Fabien du 2026-12-25) : la
    purge ne retire rien du RAG ; le PRÉAVIS les nomme, l'utilisateur les retire de « Mon RAG » s'il
    le veut — la lecture de la confirmation d'un retrait (`memory.index.rag_documents_from`).
    Une card PARTAGÉE n'est pas supprimée : son propriétaire s'en dessaisit et elle vit chez ceux
    qui l'ont reçue — elle n'est pas nommée (`_announced`). `[{'source_id', 'name', 'shared'}]`."""
    from wama.accounts.limits import MEDIA_DAYS
    from wama.common.memory.index import rag_documents_from
    from wama.common.services.released_files import freed_by
    now = timezone.now()
    instances, paths = [], []
    days = _retentions(MEDIA_DAYS, future=True).get(user.pk)
    if days:
        since, until = _notice_window(now, days_ahead, _users_with_retention().get(user.pk), days)
        for entry in RETENTION_MODELS:
            try:
                Model = django_apps.get_model(entry['model'])
            except Exception:
                continue
            instances += _announced(Model, entry, user.pk, since, until)
        paths += freed_by(instances)
    temp_days = _temp_retentions(future=True).get(user.pk)
    if temp_days:
        since, until = _notice_window(now, days_ahead, _temp_retentions().get(user.pk), temp_days)
        paths += _announced_temp(user.pk, since, until)
    return rag_documents_from(user, instances, paths)
