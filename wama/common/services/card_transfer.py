"""TRANSFÉRER une card à quelqu'un — le changement de propriétaire (2026-10-01).

Décision de Fabien (`WAMA_COLLABORATION §3bis`, cadre du 2026-09-28 : « celui qui partage DÉFINIT
les droits — lecture seule, édition, changement de propriétaire ») ; construit le 2026-10-01 à sa
demande (« on termine "Transférer à…" »). Ce n'est pas un mode de partage : après le geste, la
card n'a plus qu'UN propriétaire, le nouveau — pour passer une card sur son autre compte, ou la
confier à un collègue. Depuis le 2026-12-23, supprimer une card PARTAGÉE y mène aussi, mais par une
PROPOSITION : son propriétaire s'en dessaisit, et un héritier qui l'accepte la reprend avec ses
partages (§ « SE DESSAISIR », plus bas ; jusque-là, la supprimer la retirait aux destinataires).

RÈGLE DES FICHIERS (accordée le même jour) : *après le geste, la card ne désigne plus que des
fichiers de son nouveau propriétaire.*
  • les fichiers que la card POSSÉDAIT (domicile de l'app, `owns_file`) et que rien d'autre ne
    porte sont DÉPLACÉS chez lui — les liens suivent (`file_references.repoint`, le geste du
    gestionnaire de fichiers) ;
  • ceux qu'elle ne faisait que DÉSIGNER (temp, médiathèque de l'ancien propriétaire) ou qu'une
    autre card de l'ancien propriétaire partage encore sont COPIÉS — l'ancien garde les siens.
Jamais de bascule implicite : rien ne change de propriétaire sans ce geste.

Ce qui suit le transfert : la card sort du lot de l'ancien propriétaire (`batch_common.leave_batch`),
naît PRIVÉE chez le nouveau, qui est prévenu (notification). Une card qui porte une PERSONNE (une
voix) exige le consentement, comme un partage (`sharing.consent_subject`) — céder, c'est au moins
autant que partager.
"""
import logging
import os
from contextlib import contextmanager
from pathlib import Path

from django.db import transaction
from django.utils import timezone

from wama.common.services.sharing import RefusDePartage, consent_subject

logger = logging.getLogger(__name__)

TRANSFER_STATEMENT = (
    "Cet élément contient {subject}. En le transférant à {recipient}, je lui en cède la propriété : "
    "il pourra l'utiliser et le partager. J'atteste qu'il s'agit de la mienne, ou que j'ai l'accord "
    "de la ou des personnes concernées pour cette cession."
)


#: Céder un élément PROTÉGÉ : le verrou est nommé, et il part avec lui (`services/protection`, 2026-12-28).
TRANSFER_PROTECTION = (
    "{told}. Sa protection le suit chez {recipient}, qui en devient propriétaire.")


def _transfer_statement(subject: str, recipient: str, told: str = '') -> str:
    return ' '.join(filter(None, [
        TRANSFER_PROTECTION.format(told=told[:1].upper() + told[1:], recipient=recipient) if told else '',
        TRANSFER_STATEMENT.format(subject=subject, recipient=recipient) if subject else '']))


class TransferConsentRequired(RefusDePartage):
    """Le transfert d'un élément personnel, ou protégé, attend l'accord de celui qui le cède."""

    def __init__(self, subject: str, recipient: str, told: str = ''):
        self.subject = subject
        self.statement = _transfer_statement(subject, recipient, told)
        super().__init__(told or f"consentement requis : cet élément contient {subject}")


def find_recipient(text: str, user):
    """Le destinataire désigné par son identifiant ou son adresse e-mail — un compte ACTIF, une
    personne (pas le compte de service anonyme), et pas soi-même. Lève `RefusDePartage` sinon."""
    from django.contrib.auth import get_user_model
    from django.db.models import Q
    from wama.accounts.permissions import is_guest_account
    text = (text or '').strip()
    if not text:
        raise RefusDePartage("indiquez l'identifiant ou l'adresse e-mail du destinataire")
    matches = list(get_user_model().objects.filter(
        Q(username__iexact=text) | Q(email__iexact=text), is_active=True)[:2])
    # Ni le compte anonyme ni une identité de VISITEUR (`is_guest_account`, 2026-10-07 : seul
    # `anonymous` était écarté) — ce ne sont pas des personnes, rien ne se partage avec eux.
    if len(matches) != 1 or is_guest_account(matches[0]):
        raise RefusDePartage(f"aucun compte unique ne correspond à « {text} »")
    if matches[0].pk == getattr(user, 'pk', None):
        raise RefusDePartage("c'est déjà votre card")
    return matches[0]


#: Ce que la complétion rend au plus — assez pour choisir, trop peu pour dérouler l'annuaire.
SUGGESTION_LIMIT = 8


def suggest_recipients(user, query: str = '', limit: int = SUGGESTION_LIMIT) -> list:
    """Les PERSONNES à proposer pour « Avec une personne » et « Transférer à… » (2026-10-07,
    demande de Fabien) : `[{username, name}]`, au plus `limit`.

    - `query` (2 lettres au moins) : cherchée dans le NOM et l'IDENTIFIANT, jamais dans l'adresse
      e-mail (décision de Fabien : chercher sur le début d'une adresse permettrait d'en tester
      l'existence ; une adresse COMPLÈTE reste acceptée à l'envoi, par `find_recipient`).
      Plusieurs mots : chacun doit se trouver dans le prénom, le nom ou l'identifiant.
    - sans `query` : les personnes PROCHES — celles avec qui `user` a déjà partagé, puis les
      membres de ses projets (`WAMA_COLLABORATION §0` : la fenêtre propose d'emblée l'entité la
      plus probable).
    Seulement des personnes (`account_kind`) actives, jamais soi : ni le compte anonyme, ni les
    visiteurs, ni les comptes de test — `find_recipient` accepte encore l'identifiant EXACT d'un
    compte de test (les gestes nocturnes en dépendent), la liste ne le propose pas."""
    from django.contrib.auth import get_user_model

    from wama.accounts.permissions import (ANONYMOUS_USERNAME, TEST_ACCOUNT_PREFIX,
                                           is_guest_account)
    from wama.common.utils.search_terms import answers
    if not getattr(user, 'pk', None) or is_guest_account(user):
        return []
    people = (get_user_model().objects.filter(is_active=True)
              .exclude(pk=user.pk).exclude(username=ANONYMOUS_USERNAME)
              .exclude(username__startswith=TEST_ACCOUNT_PREFIX))
    words = (query or '').split()
    if words:
        if len(''.join(words)) < 2:
            return []
        # La règle du moteur commun, sans accents (« helene » trouve « Hélène ») et sans traduction.
        named = people.order_by('last_name', 'first_name', 'username').only('username', 'first_name', 'last_name')
        found = [p for p in named if answers(f'{p.first_name} {p.last_name} {p.username}', query)][:limit]
    else:
        from wama.common.models import ObjectGrant, ProjectMembership, user_projects
        recent = list(dict.fromkeys(
            ObjectGrant.objects.filter(granted_by=user, beneficiary__isnull=False)
            .order_by('-created_at').values_list('beneficiary_id', flat=True)[:50]))
        mates = list(ProjectMembership.objects.filter(project_id__in=user_projects(user))
                     .values_list('user_id', flat=True))
        order = list(dict.fromkeys(recent + mates))
        by_id = people.in_bulk(order)
        found = [by_id[i] for i in order if i in by_id][:limit]
    return [{'username': p.username, 'name': p.get_full_name() or p.username} for p in found]


def _moved_path(name: str, app: str, old_owner: int, new_owner: int) -> str:
    """Le chemin d'un fichier POSSÉDÉ chez le nouveau propriétaire : même place dans le domicile de
    l'app, nom rendu unique s'il est pris."""
    from django.conf import settings
    from wama.common.utils.media_paths import app_media_dir, name_in_use
    old_home, new_home = app_media_dir(app, old_owner, ''), app_media_dir(app, new_owner, '')
    candidate = new_home + name[len(old_home):]
    stem, ext = os.path.splitext(candidate)
    n = 1
    while name_in_use(Path(settings.MEDIA_ROOT) / candidate):
        candidate = f'{stem}_{n}{ext}'
        n += 1
    return candidate


def _hand_over_files(objects, new_owner) -> dict:
    """Applique la règle des fichiers à un ENSEMBLE cédé d'un bloc (une card, ou un lot et ses
    cards) ; rend `{'fields': {(label, pk): {champ: chemin}}, 'lists': {(label, pk): {champ:
    {ancien: nouveau}}}, 'moved', 'copied'}`.

    Les LISTES de chemins déclarées comptent comme les champs fichier (2026-10-02,
    `file_references.listed_paths`) : un fichier listé DÉPLACÉ voit son entrée réécrite en base par
    `repoint` (rien à reposer) ; un fichier listé COPIÉ ne change que SON ENTRÉE, jamais le champ
    entier (`_make_theirs` → `relocated_list`).

    Le partage se juge sur l'ENSEMBLE, pas card par card (même règle que `released_files.freed_by`) :
    un fichier que deux cards du même lot portent est à l'ensemble, il est DÉPLACÉ une fois et ses
    deux liens suivent ; un fichier qu'une card RESTÉE chez l'ancien porte encore est COPIÉ."""
    from django.conf import settings
    from wama.common.utils.file_references import (card_files, listed_paths, referenced_outside,
                                                   repoint)
    from wama.common.utils.media_paths import copy_into_app_input, move_file
    from wama.common.utils.queue_duplication import _note_released, copy_subfolder, home_owner, owns_file

    def files_of(obj):
        """(champ, chemin, listé ?) pour chaque fichier que la ligne porte et qui existe — lus
        par l'énumération commune (`file_references.card_files`)."""
        listed = set(listed_paths(obj))
        for field, name in card_files(obj):
            if os.path.isfile(os.path.join(settings.MEDIA_ROOT, name)):
                yield field, name, (field, name) in listed

    inside = {(o._meta.label, o.pk) for o in objects}
    owned = {name for o in objects for _f, name, _l in files_of(o) if owns_file(o, name)}
    outside = referenced_outside(owned, inside)
    fields, lists, moved_to, copied_to, moved, copied, theirs = {}, {}, {}, {}, 0, 0, {}
    for obj in objects:
        app = obj._meta.app_label
        key = (obj._meta.label, obj.pk)
        for field, name, listed in files_of(obj):
            if name in owned and name not in outside:
                if name not in moved_to:
                    new = _moved_path(name, app, obj.user_id, new_owner.pk)
                    target = os.path.join(settings.MEDIA_ROOT, new)
                    move_file(os.path.join(settings.MEDIA_ROOT, name), target)
                    repoint(name, new)               # toutes les cards de l'ensemble, provenances, note
                    moved_to[name] = new
                    moved += 1
                if listed:
                    continue                         # `repoint` a réécrit l'entrée en base
                new = moved_to[name]
            else:
                if (app, name) not in copied_to:
                    source = os.path.join(settings.MEDIA_ROOT, name)
                    if listed:
                        _dest, copied_to[(app, name)] = copy_into_app_input(
                            source, app, new_owner.pk, subfolder=copy_subfolder(name, app))
                    else:
                        _dest, copied_to[(app, name)] = copy_into_app_input(
                            source, app, new_owner.pk, subfolder=copy_subfolder(name, app),
                            for_instance=obj, field=field,
                            provenance_kind='app', provenance_ref=name)
                    copied += 1
                if home_owner(obj, name) is not None and not owns_file(obj, name):
                    theirs.setdefault(name, (obj, field))
                new = copied_to[(app, name)]
                if listed:
                    lists.setdefault(key, {}).setdefault(field, {})[name] = new
                    continue
            fields.setdefault(key, {})[field] = new
    # Une version cédée : sa copie suit, le fichier de l'originale reste à qui il est — libéré pour lui si plus rien,
    # hors de l'ensemble cédé, ne le désigne.
    for name in set(theirs) - referenced_outside(theirs, inside):
        obj, field = theirs[name]
        _note_released(obj, field, name)
    return {'fields': fields, 'lists': lists, 'moved': moved, 'copied': copied}


def _hand_over_inputs(obj, new_owner):
    """Les fichiers de ses ports SANS colonne (table commune des entrées, `port_fields`,
    2026-11-25) suivent la card, sous la règle des fichiers de `_hand_over_files` : POSSÉDÉ par la
    card (`owns_file`, jugé AVANT le changement de propriétaire) et désigné par rien d'autre, il est
    DÉPLACÉ chez le nouveau ; sinon COPIÉ chez lui. La ligne lui appartient ensuite."""
    from django.conf import settings
    from wama.common.utils.file_references import is_referenced_elsewhere
    from wama.common.utils.media_paths import copy_into_app_input, move_file
    from wama.common.utils.port_fields import input_rows
    from wama.common.utils.queue_duplication import owns_file, release_held_file
    for row in input_rows(obj):
        name = row.file.name
        source = os.path.join(settings.MEDIA_ROOT, name)
        if os.path.isfile(source):
            if owns_file(obj, name) and not is_referenced_elsewhere(
                    name, label=row._meta.label, pk=row.pk, field='file'):
                new = _moved_path(name, row.app, obj.user_id, new_owner.pk)
                target = os.path.join(settings.MEDIA_ROOT, new)
                move_file(source, target)
            else:
                _dest, new = copy_into_app_input(source, row.app, new_owner.pk)
                if not owns_file(obj, name):
                    release_held_file(obj, name, holder=row, holder_field='file', origin='file')
            row.file.name = new
        row.user = new_owner
        row.save(update_fields=['file', 'user'])


def _make_theirs(obj, new_owner, fields, lists=None, *, keep_shares: bool = False):
    """La ligne devient celle du nouveau propriétaire : ses chemins, lui, privée. Une liste de
    chemins ne voit changer que les ENTRÉES copiées (`lists` : {champ: {ancien: nouveau}}).
    `keep_shares` (la reprise d'un élément dont le propriétaire se dessaisit, 2026-12-23) : sa
    portée reste — l'élément continue de vivre chez ceux qui l'ont reçu. Un modèle qui garde trace de son
    ANCIEN propriétaire le déclare (`change_hands` : un asset, la card dont il sort). Une ligne de catalogue (un
    skill, un thème) change d'AUTEUR par le même chemin (`owner_field_of`, 2026-12-29)."""
    from wama.common.models import owner_field_of
    from wama.common.utils.file_references import relocated_list
    obj.refresh_from_db()
    former = getattr(obj, owner_field_of(type(obj)), None)
    if hasattr(type(obj), 'change_hands'):
        obj.change_hands(new_owner)
    _hand_over_inputs(obj, new_owner)
    for name, value in (fields or {}).items():
        setattr(obj, name, value)
    for name, mapping in (lists or {}).items():
        setattr(obj, name, relocated_list(getattr(obj, name), mapping))
    setattr(obj, owner_field_of(type(obj)), new_owner)
    for name, value in (('visibility', 'private'), ('scope_org_unit', None), ('scope_project', None)):
        if not keep_shares and any(f.name == name for f in obj._meta.concrete_fields):
            setattr(obj, name, value)
    _free_name(obj)
    obj.save()
    keep_handover(obj, former, new_owner)


def keep_handover(obj, former, new_owner) -> None:
    """La MÉMOIRE d'une cession, une ligne `ObjectGrant` de propriété accordée (2026-12-30) : une card cédée s'ouvre à
    son nouveau propriétaire même si son app lui est fermée (`app_access.received_ids`) — il ne l'a pas faite, on la
    lui a donnée. Une card d'une file seulement ; la ligne d'une proposition acceptée fait foi quand elle existe."""
    from django.utils import timezone

    from wama.common.models import ObjectGrant, ScopedVisibility
    if not isinstance(obj, ScopedVisibility) or not hasattr(type(obj)._default_manager, 'visible_to'):
        return
    key = dict(object_type=obj._meta.label, object_id=obj.pk, beneficiary=new_owner, level=ObjectGrant.LEVEL_OWN,
               state=ObjectGrant.STATE_GRANTED)
    if not ObjectGrant.objects.filter(**key).exists():
        ObjectGrant.objects.create(**key, granted_by=former, answered_at=timezone.now())


#: Le refus d'une ligne sans nom à elle, que son nouveau propriétaire a déjà.
ALREADY_THEIRS = "son nouveau propriétaire en a déjà un identique"


def _free_name(obj) -> None:
    """Un nom que le nouveau propriétaire a déjà pris est numéroté, comme celui d'un asset (`change_hands`). Une ligne
    sans nom à elle (une prononciation : un mot, une langue) qu'il a déjà ne se cède pas."""
    from django.core.exceptions import ValidationError
    from wama.common.registries import family_of
    if family_of(obj) is None:
        return
    base = getattr(obj, 'name', '')
    for n in range(2, 100):
        try:
            obj.validate_unique()
            obj.validate_constraints()
            return
        except ValidationError:
            if not base:
                break
            obj.name = f'{base} ({n})' if ' ' in base else f'{base}-{n}'
    raise RefusDePartage(ALREADY_THEIRS)


def _check_transferable(user, objects):
    from wama.common.models import owner_field_of, owner_id_of
    for obj in objects:
        if not any(f.name == owner_field_of(type(obj)) for f in obj._meta.concrete_fields):
            raise RefusDePartage("cet élément n'est pas transférable (pas de propriétaire direct)")
        if owner_id_of(obj) != getattr(user, 'pk', None):
            raise RefusDePartage("seul le propriétaire peut transférer")
        from wama.common.services.process_runs import OPEN_STATES
        if getattr(obj, 'status', '') in OPEN_STATES:
            raise RefusDePartage("traitement en cours : transférez une fois terminé")


def _bring_inputs_back(elements) -> None:
    """L'entrée d'une card déposée n'est plus que dans le dossier connecté de celui qui la cède
    (`light_inputs`) : elle revient avant de partir — le nouveau propriétaire n'a pas ce dossier. De même
    l'entrée POINTÉE (2026-12-21) : son lien devient une copie. Un fichier injoignable refuse le transfert
    en disant pourquoi."""
    from wama.common.services.light_inputs import InputUnreachable, bring_into_wama
    for element in elements:
        try:
            bring_into_wama(element)
        except InputUnreachable as exc:
            raise RefusDePartage(str(exc)) from exc


def _consent(user, objects, recipient, consent: bool, accepted: bool = False):
    """`[(élément, sujet, ce qu'on dit de sa protection)]` à consentir (une card qui porte une personne, un
    élément protégé) ; lève s'il manque l'accord. `accepted` : l'héritier reprend ce dont `user` s'est DESSAISI
    (`answer_cession`) — le propriétaire l'a décidé en le retirant, et sa protection le suit : l'accord ne se
    redemande pas à celui qui reprend, qui ne pouvait donc jamais accepter (2026-12-29)."""
    from wama.common.services.protection import DECIDED_IN_WAMA, held_by_another, told_of
    from wama.common.services.protection_context import a_person_decides
    if reason := held_by_another(user, objects):
        raise RefusDePartage(reason)
    subjects = [(o, s, '') for o in objects if (s := consent_subject(o))]
    told = told_of(objects)
    if told and not a_person_decides():
        raise RefusDePartage(DECIDED_IN_WAMA)
    if (subjects or (told and not accepted)) and not consent:
        raise TransferConsentRequired(subjects[0][1] if subjects else '', recipient.username, told)
    return subjects + ([(objects[0], '', told)] if told else [])


def _keep_protection(objects) -> None:
    """Ce qui change de mains quitte les classeurs et les projets de celui qui cède : la protection qu'il en
    tenait reste sur lui."""
    from wama.common.models import Binder, Project
    from wama.common.services.protection import keep_on_leaving
    keep_on_leaving(objects, Binder, Project)


def _record_consents(user, subjects, recipient):
    """`user` : qui a donné l'accord — le propriétaire, ou qui examine ce que laisse un compte supprimé."""
    from wama.common.models import ShareConsent
    for obj, subject, told in subjects:
        ShareConsent.objects.create(
            object_type=obj._meta.label, object_id=obj.pk, user=user, username=user.username,
            visibility='transfer', subject=subject or told,
            statement=_transfer_statement(subject, recipient.username, told))


def _label(obj) -> str:
    """Le nom d'une card dans une notification : son ENTRÉE déclarée — celle de sa fiche Infos
    (`batch_identity.element_entries`, 2026-10-19) —, sinon un champ de nom, sinon son numéro."""
    from wama.common.services.batch_identity import element_entries, entry_label
    try:
        declared = entry_label(element_entries([obj])[0])      # le vrai nom, pas celui du disque
    except Exception:
        declared = ''
    return str(declared or getattr(obj, 'name', '') or getattr(obj, 'filename', '') or
               getattr(obj, 'input_filename', '') or f'#{obj.pk}')


def _still_shared(objects, new_owner, it: str) -> str:
    """Ce que le nouveau propriétaire lit du partage de ce qu'il reçoit : la PORTÉE est retirée, les autres
    personnes à qui l'ancien l'avait donné la gardent (`access_requests.transmitted`) — on ne dit pas « privée »."""
    if _persons_in_force(objects, exclude=new_owner):
        return (f"{it} reste partagé{'e' if it == 'Elle' else ''} avec des personnes choisies par son ancien "
                "propriétaire : ce partage ne se retire qu'avec leur accord.")
    return (f"{it} est privé{'e' if it == 'Elle' else ''} : à vous de "
            f"{'la' if it == 'Elle' else 'le'} partager si besoin.")


def transfer_card(user, element, recipient, consent: bool = False, *,
                  keep_shares: bool = False, accepted: bool = False, agreed_by=None) -> dict:
    """Cède `element` (une card de `user`) à `recipient`. Rend un compte-rendu
    `{'to', 'moved', 'copied', 'lot'}` ; lève `RefusDePartage` (motif pour l'utilisateur) ou
    `TransferConsentRequired` (le texte à valider). `keep_shares` : la REPRISE d'un élément dont
    `user` se dessaisit (`answer_cession`) — ses partages restent, la reprise prévient elle-même.
    `agreed_by` : qui a donné `consent` quand ce n'est pas `user` (son compte est supprimé)."""
    from wama.common.utils.notifications import notify_in_app
    _check_transferable(user, [element])
    subjects = _consent(user, [element], recipient, consent, accepted)

    from wama.common.services.lineage import left_text, left_to
    from wama.common.utils.derived_cards import cut_families
    from wama.common.utils.media_paths import copies_undone_on_failure
    kept = left_text(left_to(user, [element]))           # lu AVANT que la card change de mains
    with copies_undone_on_failure(), transaction.atomic():
        _bring_inputs_back([element])
        _keep_protection([element])
        cut_families([element], recipient)
        lot = leave_lot(element, user)
        handed = _hand_over_files([element], recipient)
        key = (element._meta.label, element.pk)
        _make_theirs(element, recipient, handed['fields'].get(key), handed['lists'].get(key),
                     keep_shares=keep_shares)
        _record_consents(agreed_by or user, subjects, recipient)

    if keep_shares:
        return {'to': recipient.username, 'moved': handed['moved'], 'copied': handed['copied'],
                'lot': lot.pk if lot is not None else None}
    notify_in_app([recipient], 'card_transferred',
                  f"{user.username} vous a transféré une card",
                  body=(f"« {_label(element)} » ({element._meta.app_label}) est désormais à vous, "
                        f"avec ses fichiers. " + _still_shared([element], recipient, 'Elle')),
                  url=f'/{element._meta.app_label}/')
    logger.info('[transfer] %s#%s : %s → %s (%d déplacé(s), %d copié(s))', element._meta.label,
                element.pk, user.username, recipient.username, handed['moved'], handed['copied'])
    return {'to': recipient.username, 'moved': handed['moved'], 'copied': handed['copied'],
            'lot': lot.pk if lot is not None else None, 'kept': kept}


def transfer_lot(user, lot, element_model, recipient, consent: bool = False, *,
                 keep_shares: bool = False, accepted: bool = False, agreed_by=None) -> dict:
    """Cède un LOT ENTIER (2026-10-01, demande de Fabien : « un trou important ; le fonctionnement
    d'un batch est proche de celui d'une card ») : le lot ET toutes ses cards changent de
    propriétaire d'un bloc. Rien ne sort du lot — c'est le lot qui part, rangé tel quel chez le
    nouveau. Mêmes gardes que la card (propriétaire, rien en cours, consentement si une card porte
    une personne) ; règle des fichiers jugée sur l'ENSEMBLE (`_hand_over_files`). `keep_shares`,
    `agreed_by` : comme pour une card (`transfer_card`)."""
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.notifications import notify_in_app
    elements = list(batch_elements(lot, element_model))
    objects = [lot, *elements]
    _check_transferable(user, objects)
    subjects = _consent(user, objects, recipient, consent, accepted)

    from wama.common.services.lineage import left_text, left_to
    from wama.common.utils.derived_cards import cut_families
    from wama.common.utils.media_paths import copies_undone_on_failure
    kept = left_text(left_to(user, objects))
    with copies_undone_on_failure(), transaction.atomic():
        _bring_inputs_back(elements)
        _keep_protection(objects)
        cut_families(objects, recipient)
        handed = _hand_over_files(objects, recipient)
        for obj in objects:
            key = (obj._meta.label, obj.pk)
            _make_theirs(obj, recipient, handed['fields'].get(key), handed['lists'].get(key),
                         keep_shares=keep_shares)
        _record_consents(agreed_by or user, subjects, recipient)

    if keep_shares:
        return {'to': recipient.username, 'moved': handed['moved'], 'copied': handed['copied'],
                'cards': len(elements)}
    app = element_model._meta.app_label
    notify_in_app([recipient], 'card_transferred',
                  f"{user.username} vous a transféré un lot de {len(elements)} card(s)",
                  body=(f"Le lot ({app}) est désormais à vous, avec ses cards et leurs fichiers. "
                        + _still_shared(objects, recipient, 'Il')),
                  url=f'/{app}/')
    logger.info('[transfer] lot %s#%s (%d card(s)) : %s → %s (%d déplacé(s), %d copié(s))',
                lot._meta.label, lot.pk, len(elements), user.username, recipient.username,
                handed['moved'], handed['copied'])
    return {'to': recipient.username, 'moved': handed['moved'], 'copied': handed['copied'],
            'cards': len(elements), 'kept': kept}


# ── SE DESSAISIR d'un élément PARTAGÉ (2026-12-23, marche M1 de `WAMA_COLLABORATION §4.8`) ───────
# Décisions de Fabien : *« un élément partagé, supprimé par l'utilisateur qui l'a partagé, doit
# continuer à vivre chez l'utilisateur qui a reçu le partage »* ; supprimer ne retire que l'accès de
# son propriétaire ; la propriété passe à un HÉRITIER qui l'ACCEPTE — la cession ci-dessus, sa portée
# et ses autres partages gardés (`keep_shares`). L'ordre : le NIVEAU d'abord quand l'élément est
# partagé à un niveau (« c'est le niveau qui tient la priorité » : ses responsables — marche M3, à
# construire —, d'ici là les administrateurs) ; puis les personnes qui l'ont reçu personnellement,
# membres du niveau compris (le niveau ne parle pas pour eux quand il refuse, précision de Fabien du
# même soir), les COLLABORATEURS avant les lecteurs, chacun dans l'ordre de partage ; sans niveau,
# les administrateurs ferment la marche. UN seul propriétaire : les partages se TRANSMETTENT tels
# quels, l'héritier ne les recrée pas et ne peut les retirer qu'avec l'accord (`share_removal`). Un
# refus, ou le silence au-delà du délai (`share_answer_days`, relance à `share_reminder_days`),
# passe au suivant ; une personne déjà sollicitée par ce propriétaire ne l'est plus, ni un ancien
# propriétaire. Personne → l'élément revient à son propriétaire, qui en est prévenu.
#
# La proposition est une ligne `ObjectGrant` `offered`, niveau `own`, posée sur l'ENTRÉE de file
# (le lot, ou la card seule dans son lot) : la même table, la même page, la même réponse
# (`access_requests.answer_offer`) qu'une proposition de partage. Tant qu'elle attend, l'élément
# n'est plus dans la file de son propriétaire (`ObjectGrant.relinquished_ids`).

CESSION_KIND, REMINDER_KIND = 'ownership_offered', 'ownership_reminder'


def _cession_lines(obj):
    """Les propositions de PROPRIÉTÉ posées sur `obj`, quel qu'en soit l'état."""
    from wama.common.models import ObjectGrant
    return ObjectGrant.objects.filter(object_type=obj._meta.label, object_id=obj.pk, offered=True,
                                      level=ObjectGrant.LEVEL_OWN)


def _scope_of(obj) -> tuple:
    """La portée de `obj`, son unité et son projet avec elle — `('private',)` quand il n'en a pas."""
    from wama.common.models import ScopedVisibility, scope_ids
    scope = getattr(obj, 'visibility', ScopedVisibility.VIS_PRIVATE)
    return (scope, *(scope_ids(obj) if scope != ScopedVisibility.VIS_PRIVATE else ()))


def _audience(obj) -> tuple:
    """À qui `obj` est ouvert EN CE MOMENT : sa portée, et chaque personne avec son droit. Un lot ne se cède
    d'un bloc que si sa ligne dit la même chose que chacune de ses cards : elle garde le partage d'une card
    qui l'a quitté, et porte celui de chaque card partagée à part (`sharing._person_objects`) — ses
    héritiers recevraient les cards partagées à d'autres (relecture du 2026-12-27)."""
    from wama.common.models import ObjectGrant
    return (_scope_of(obj),
            frozenset(ObjectGrant.in_force().filter(
                object_type=obj._meta.label, object_id=obj.pk, beneficiary__isnull=False,
                level__in=ObjectGrant.VISIBLE_LEVELS).values_list('beneficiary_id', 'level')))


def _farthest(lines):
    """Jusqu'à quand valent ces droits, le plus long l'emportant — None : sans échéance."""
    ends = [line.expires_at for line in lines]
    return None if None in ends else max(ends)


def _lot_rights(by_card, cards: int) -> dict:
    """Ce qu'un lot de `cards` cards dit à une personne, `{droit: échéance}`, d'après ce que chacune lui donne
    (`{card: [lignes]}`) : il se VOIT aussi longtemps que l'une d'elles ; il ne donne PLUS que la lecture que si
    TOUTES le donnent, et jusqu'à la première qui cesse."""
    from wama.common.models import ObjectGrant
    rank = ObjectGrant.VISIBLE_LEVELS.index
    rights = {ObjectGrant.LEVEL_READ: _farthest([line for rows in by_card.values() for line in rows])}
    if len(by_card) == cards:
        level = min((max((line.level for line in rows), key=rank) for rows in by_card.values()), key=rank)
        if level != ObjectGrant.LEVEL_READ:
            ends = [_farthest([line for line in rows if rank(line.level) >= rank(level)]) for rows in by_card.values()]
            until = min((end for end in ends if end is not None), default=None)
            if until == rights[ObjectGrant.LEVEL_READ]:
                return {level: until}
            rights[level] = until
    return rights


def align_lot(lot, element_model, owner=None) -> None:
    """La ligne de partage d'un lot dit ce que disent ses CARDS, après tout geste qui en change le contenu
    (sortir, déplacer, fusionner une card, 2026-12-27) ou qui partage l'une d'elles : la file se lit par les lots
    (`sharing._person_objects`), donc un lot qui GARDE le partage d'une card partie prévient des gens d'un
    retrait qui ne les regarde pas, et un lot qui N'A PAS celui d'une card arrivée la cache à qui l'avait reçue.
    Une card privée qui y entre le reste (`batch_common.visible_members`).

    Le droit de COLLABORER se lit sur le lot pour chacune de ses cards (`access_requests.collaboration_grant`) :
    il n'y est que si toutes le donnent (`_lot_rights`). Un droit donné par un classeur et un partage direct
    restent deux lignes, retirées chacune à part. Personne n'est prévenu, et aucun classeur n'y lit un retrait à
    la main : rien n'est donné ni repris, l'accès suit la card.

    Un lot n'a qu'UNE portée : celle qui couvre les autres (`scope_covers`) ; quand aucune ne le fait (une unité,
    un projet), il garde la sienne, et les cards de l'autre ne se retrouvent que par « Mes partages »."""
    from wama.common.models import ObjectGrant, ScopedVisibility
    from wama.common.services.share_removal import scope_covers
    from wama.common.services.sharing import _porte_la_visibilite, _poser
    from wama.common.utils.batch_common import batch_elements
    cards = [c for c in batch_elements(lot, element_model) if _porte_la_visibilite(c)]
    if not cards or not _porte_la_visibilite(lot):
        return
    lines = ObjectGrant.in_force().filter(beneficiary__isnull=False,
                                          level__in=ObjectGrant.VISIBLE_LEVELS).order_by('pk')
    given: dict = {}
    for line in lines.filter(object_type=element_model._meta.label, object_id__in=[c.pk for c in cards]):
        by_card = given.setdefault((line.beneficiary_id, line.through_binder_id), {})
        by_card.setdefault(line.object_id, []).append(line)
    said: dict = {}
    for line in lines.filter(object_type=lot._meta.label, object_id=lot.pk):
        said.setdefault((line.beneficiary_id, line.through_binder_id), []).append(line)
    now = timezone.now()
    for who in {**given, **said}:
        wanted, held = _lot_rights(given[who], len(cards)) if who in given else {}, said.get(who, [])
        kept = {level: next((line for line in held if line.level == level), None) for level in wanted}
        spare = [line for line in held if line not in kept.values()]
        for level, until in wanted.items():
            line = kept[level] or (spare.pop() if spare else None)
            if line is None:
                model_line = next(iter(given[who].values()))[0]
                ObjectGrant.objects.create(
                    object_type=lot._meta.label, object_id=lot.pk, surface=model_line.surface,
                    beneficiary_id=who[0], state=ObjectGrant.STATE_GRANTED, granted_by_id=model_line.granted_by_id,
                    level=level, answered_at=now, expires_at=until, through_binder_id=who[1])
            elif (line.level, line.expires_at) != (level, until):
                ObjectGrant.objects.filter(pk=line.pk).update(level=level, expires_at=until)
        ObjectGrant.objects.filter(pk__in=[line.pk for line in spare]).update(
            state=ObjectGrant.STATE_REVOKED, answered_at=now, through_binder=None)
    scopes = {scope: card for card in reversed(cards)
              if (scope := _scope_of(card))[0] != ScopedVisibility.VIS_PRIVATE}
    if not scopes:
        if _scope_of(lot)[0] != ScopedVisibility.VIS_PRIVATE:
            _poser(lot, ScopedVisibility.VIS_PRIVATE, None, None, owner, by_hand=False)
        return
    held = _scope_of(lot)
    ranked = sorted(scopes, key=lambda scope: scope != held)              # la sienne d'abord, à égalité
    wanted = next((wide for wide in ranked if all(wide == other or scope_covers(wide, other) for other in scopes)),
                  ranked[0])
    if wanted != held:
        # Posée comme la card l'a reçue : par le même classeur, du même auteur.
        line = ObjectGrant.in_force().filter(
            object_type=element_model._meta.label, object_id=scopes[wanted].pk, beneficiary__isnull=True,
            visibility=wanted[0]).select_related('granted_by', 'through_binder').first()
        _poser(lot, *wanted, (line and line.granted_by) or owner, through=line and line.through_binder,
               by_hand=False)


def leave_lot(element, owner=None):
    """Sort `element` de son lot (`leave_batch`) et remet la ligne de ce lot à ce que disent les cards qui y
    RESTENT (`align_lot`) — ses destinataires seraient sinon comptés parmi ceux du lot (`_audience`). Rend le
    lot quitté."""
    from wama.common.utils.batch_common import batch_of, leave_batch
    if (held := batch_of(element)) is not None:
        carry_rights([held], type(element))
    lot = leave_batch(element)
    if lot is not None and (left := type(lot)._default_manager.filter(pk=lot.pk).first()) is not None:
        align_lot(left, type(element), owner)
    return lot


def carry_rights(lots, model, but=(), taken=None, spare=None) -> None:
    """Le droit de CHANGER (modification, collaboration) porté par un LOT s'écrit sur chacune de ses cards que la personne VOIT — partager un
    lot, c'est partager ses cards : une card le garde quand elle change de lot, et le lot peut ensuite dire moins
    sans rien reprendre. `but` : les cards qui viennent d'y entrer — ce lot ne leur donne rien ; `taken` :
    `(personne, card)`, celle qu'on est en train de lui retirer ; `spare` : une ligne à laisser
    telle quelle."""
    from wama.common.models import ObjectGrant
    from wama.common.utils.batch_common import batch_elements
    by_pk = {lot.pk: lot for lot in lots}
    if not by_pk:
        return
    for line in ObjectGrant.in_force().filter(
            object_type=next(iter(by_pk.values()))._meta.label, object_id__in=by_pk,
            level__in=(ObjectGrant.LEVEL_FORK, ObjectGrant.LEVEL_COLLABORATE),
            beneficiary__isnull=False).exclude(pk=spare).select_related('beneficiary'):
        inside = [c.pk for c in batch_elements(by_pk[line.object_id], model)
                  if c.pk not in but and (line.beneficiary_id, c.pk) != taken]
        _write_right(line, model, seen_by(line.beneficiary, model, inside))


def seen_by(person, model, pks) -> list:
    from wama.common.utils.scoping import listable_by
    return sorted(listable_by(model._default_manager.all(), person).filter(pk__in=pks).values_list('pk', flat=True))


def _write_right(line, model, pks) -> None:
    """Écrit sur les cards `pks` de `model` le droit de `line` (son niveau) — jamais au-delà de ce droit, ni du
    partage que la personne a de la card."""
    from wama.common.models import ObjectGrant
    rank = ObjectGrant.VISIBLE_LEVELS.index
    held: dict = {}
    for row in ObjectGrant.in_force().filter(
            object_type=model._meta.label, object_id__in=pks, beneficiary_id=line.beneficiary_id,
            level__in=ObjectGrant.VISIBLE_LEVELS).exclude(pk=line.pk):
        held.setdefault(row.object_id, []).append(row)
    for pk in pks:
        rows = held.get(pk, [])
        ends = [end for end in (line.expires_at, _farthest(rows) if rows else None) if end is not None]
        until = min(ends, default=None)
        own = [row for row in rows if row.through_binder_id == line.through_binder_id]
        if any(rank(row.level) >= rank(line.level)
               and (row.expires_at is None or (until is not None and row.expires_at >= until)) for row in own):
            continue
        if (same := next((row for row in own if row.expires_at == until), None)) is not None:
            ObjectGrant.objects.filter(pk=same.pk).update(level=line.level)
            continue
        ObjectGrant.objects.create(
            object_type=model._meta.label, object_id=pk, surface=line.surface, beneficiary_id=line.beneficiary_id,
            level=line.level, state=ObjectGrant.STATE_GRANTED, granted_by_id=line.granted_by_id,
            answered_at=timezone.now(), expires_at=until, through_binder_id=line.through_binder_id)


def lots_among(objects) -> list:
    """`[(lot, modèle de ses cards)]` : ceux de `objects` qui sont des LOTS."""
    from wama.common.utils.batch_common import surface_for_batch_model
    from wama.common.utils.preview_registry import PreviewRegistry
    surfaces = {kind: surface_for_batch_model(kind) for kind in {type(obj) for obj in objects}}
    return [(obj, PreviewRegistry.get_model(surfaces[type(obj)])) for obj in objects if surfaces[type(obj)]]


@contextmanager
def lots_kept_true(objects, owner=None):
    """Autour d'un geste qui écrit la même chose sur une card et sur son lot (un partage, une portée) : ce que le
    lot SEUL donnait s'écrit d'abord sur ses cards (`carry_rights`) ; après, il redit ce qu'elles disent
    (`align_lot`) — une sœur garde ainsi ce qu'elle avait, et rien ne s'ouvre qu'on n'ait donné."""
    lots = lots_among(objects)
    for lot, model in lots:
        carry_rights([lot], model)
    yield
    for lot, model in lots:
        align_lot(lot, model, owner)


def seen_in(obj, person) -> list:
    """Les cards de `obj` (un lot, ou une card) que `person` voit."""
    from wama.common.utils.batch_common import batch_elements
    for lot, model in lots_among([obj]):
        return seen_by(person, model, [c.pk for c in batch_elements(lot, model)])
    return seen_by(person, type(obj), [obj.pk])


def settle_right(grant, obj, owner) -> list:
    """Une collaboration, ou une modification, ACCORDÉE sur demande (`access_requests.answer`), sur `obj` — un lot, l'entrée de file, ou
    une card. Elle vaut pour les cards que la personne voit, aussi longtemps qu'elle les voit : si le lot en
    porte d'autres, la ligne se pose sur les premières, et le lot n'en dit rien — rend alors ces cards."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import entry_of
    from wama.common.utils.batch_common import batch_elements
    model = next((model for _lot, model in lots_among([obj])), type(obj))
    is_lot, lot = model is not type(obj), entry_of(obj)
    seen = seen_in(obj, grant.beneficiary) if is_lot else [obj.pk]
    whole = is_lot and len(seen) == len(batch_elements(obj, model))
    if is_lot or lot is not obj:
        carry_rights([lot], model, spare=None if whole else grant.pk)
    if is_lot and not whole:
        _write_right(grant, model, seen[1:])
        grant.object_type, grant.object_id = model._meta.label, seen[0]
    if not whole:
        rows = ObjectGrant.in_force().filter(
            object_type=grant.object_type, object_id=grant.object_id, beneficiary_id=grant.beneficiary_id,
            level__in=ObjectGrant.VISIBLE_LEVELS).exclude(pk=grant.pk)
        grant.expires_at = _farthest(rows) if rows else grant.expires_at
        grant.save(update_fields=['object_type', 'object_id', 'expires_at'])
    if is_lot or lot is not obj:
        align_lot(lot, model, owner)
    return seen if is_lot and not whole else []


def _requests_follow(lots, model) -> None:
    """Une demande d'accès EN ATTENTE sur le lot d'une seule card vise cette card : elle la suit, plutôt que de
    se clore avec un lot que le rangement va vider."""
    from wama.common.models import ObjectGrant
    from wama.common.utils.batch_common import batch_elements
    for lot in lots:
        waiting = ObjectGrant.objects.filter(
            object_type=lot._meta.label, object_id=lot.pk, state=ObjectGrant.STATE_REQUESTED, offered=False,
            level__in=(ObjectGrant.LEVEL_FORK, ObjectGrant.LEVEL_COLLABORATE, ObjectGrant.LEVEL_OWN))
        if waiting.exists() and len(inside := list(batch_elements(lot, model))) == 1:
            waiting.update(object_type=model._meta.label, object_id=inside[0].pk)


@contextmanager
def lots_follow(cards, owner=None):
    """Le temps d'un RANGEMENT de `cards` (sortir d'un lot, déplacer, fusionner, regrouper à l'arrivée) : les
    lots qu'elles quittent et ceux qui les reçoivent disent ensuite ce que disent leurs cards (`align_lot`),
    chacune gardant le droit de collaborer qu'elle avait (`carry_rights`). D'un bloc : un geste qui
    échoue ne laisse ni droit déplacé, ni lot mal dit."""
    from wama.common.services.protection import keep_on_leaving
    from wama.common.utils.batch_common import batch_model_for, batch_of, prefetch_batches
    cards = list(cards)
    if not cards:
        yield
        return
    model, moved = type(cards[0]), {c.pk for c in cards}

    def lots_now():
        rows = list(model._default_manager.filter(pk__in=moved))
        prefetch_batches(rows)
        return {lot.pk: lot for lot in map(batch_of, rows) if lot is not None}
    with transaction.atomic():
        before = lots_now()
        keep_on_leaving(cards, batch_model_for(model))      # la protection du lot quitté reste sur la card
        carry_rights(before.values(), model)
        _requests_follow(before.values(), model)
        yield
        after = lots_now()
        carry_rights([lot for pk, lot in after.items() if pk not in before], model, but=moved)
        lots = {**before, **after}
        if lots:                                  # relus : le geste a pu en vider un, donc l'effacer
            for lot in type(next(iter(lots.values())))._default_manager.filter(pk__in=lots):
                align_lot(lot, model, owner)


def _entry_to_cede(element):
    """Ce que cède le retrait de `element` : son LOT quand il en est la seule card (la file range une
    card seule dans un lot d'une card) et qu'il est ouvert aux mêmes (`_audience`), sinon la card — qui
    sort alors de son lot."""
    from wama.common.utils.batch_common import batch_elements, batch_of
    lot = batch_of(element)
    if (lot is not None and [e.pk for e in batch_elements(lot, type(element))] == [element.pk]
            and _audience(lot) == _audience(element)):
        return lot
    return element


def _shared_among(objects) -> list:
    """Ceux des `objects` qui sont partagés EN CE MOMENT — une portée, ou une personne qui l'a ACCEPTÉ.
    Une proposition de partage encore sans réponse ne compte pas : rien n'est vu avant l'accord."""
    from wama.common.models import ObjectGrant, ScopedVisibility
    granted = set()
    for label in {o._meta.label for o in objects}:
        granted |= {(label, pk) for pk in ObjectGrant.in_force().filter(
            object_type=label, object_id__in=[o.pk for o in objects if o._meta.label == label],
            beneficiary__isnull=False, level__in=ObjectGrant.VISIBLE_LEVELS)
            .values_list('object_id', flat=True)}
    return [o for o in objects if (o._meta.label, o.pk) in granted or getattr(
        o, 'visibility', ScopedVisibility.VIS_PRIVATE) != ScopedVisibility.VIS_PRIVATE]


def opened(element) -> bool:
    """`element` est-il ouvert à quelqu'un d'autre EN CE MOMENT, lui-même (pas par son lot) ?"""
    return bool(_shared_among([element]))


def _shared_part(target, objects) -> list:
    """Ce qui est cédé de `target` et de ce qu'il emporte (`_ceded_objects`) : tout, certaines de ses
    cards, ou rien ([]). Les CARDS d'un lot décident, pas la ligne posée sur lui : partager UNE card la
    pose aussi sur son lot (`sharing._person_objects`, la file se lit par les lots), et ses sœurs
    restées privées ne sont vues de personne — les céder les donnerait (relecture du 2026-12-27). Des
    cards partagées à des personnes DIFFÉRENTES se cèdent chacune aux siennes, jamais en lot."""
    from wama.common.services.sharing import _porte_la_visibilite
    cards = [o for o in objects if o is not target and _porte_la_visibilite(o)]
    shared = _shared_among(cards or objects)
    whole = not cards or len(shared) == len(cards)
    if whole and cards and target is not None:
        said = _audience(target)
        whole = all(_audience(card) == said for card in cards)
    return list(objects) if shared and whole else shared


def _shared_now(objects) -> bool:
    """`objects` — une entrée et ce qu'elle emporte, le lot en tête — porte-t-il un partage en vigueur
    (`_shared_part`) ?"""
    from wama.common.models import BatchMixin
    lot = next((o for o in objects if isinstance(o, BatchMixin)), None)
    return bool(_shared_part(lot, objects))


def _covered_by_level(obj, person) -> bool:
    """La portée de `obj` (unité, projet, public) couvre-t-elle `person` ? Lu par le filtre commun
    (`scope_branches`), sans la branche du propriétaire ni celle des personnes."""
    from django.db.models import Q
    from wama.common.models import owner_field_of, scope_branches
    model = type(obj)
    branches = scope_branches(person, owner_field=owner_field_of(model), model=model)
    q = Q(pk__in=[])
    for level in ('public', 'unit', 'project'):
        if level in branches:
            q |= branches[level]
    return model._default_manager.filter(q, pk=obj.pk).exists()


#: Ce que l'héritier lit, selon l'étape qui le sollicite (`_stages`).
STAGE_REASONS = {
    'level': ("Il est partagé à un niveau : c'est le niveau qui le reprend — vous, comme responsable "
              "du niveau ou, à défaut de responsable, administrateur. "),
    'person': '',
    'admins': "Personne d'autre ne l'a repris : un administrateur le reprend. ",
}


def _stages(owner, obj) -> list:
    """Les héritiers de `obj`, par ÉTAPES (une étape = ceux qu'on sollicite ensemble) — l'ordre
    décidé le 2026-12-23 (en-tête de section). Rend `[(raison, [User, …]), …]`, raison clé de
    `STAGE_REASONS`, sans étape vide."""
    from wama.accounts.permissions import administrators, level_managers
    from wama.common.models import ObjectGrant, ScopedVisibility
    lines = _cession_lines(obj)
    excluded = ({owner.pk} | set(lines.values_list('beneficiary_id', flat=True))
                | set(lines.filter(state=ObjectGrant.STATE_GRANTED)
                      .values_list('granted_by_id', flat=True)))
    persons, seen = [], set()
    shares = (ObjectGrant.in_force()
              .filter(object_type=obj._meta.label, object_id=obj.pk, beneficiary__isnull=False,
                      level__in=ObjectGrant.VISIBLE_LEVELS)
              .select_related('beneficiary').order_by('created_at'))
    for share in sorted(shares, key=lambda g: -ObjectGrant.VISIBLE_LEVELS.index(g.level)):
        person = share.beneficiary
        if person.pk not in excluded and person.pk not in seen and person.is_active:
            seen.add(person.pk)
            persons.append(person)
    # Le niveau couvre les siens, mais ne parle pas pour eux quand il REFUSE : celui qui l'a reçu
    # personnellement reste un héritier, après le niveau (Fabien, 2026-12-23 — cas « reçu d'abord en
    # personne, puis partagé à son laboratoire » : « le niveau est sollicité d'abord en suivant la
    # cascade »). Jusque-là, un membre couvert n'était jamais sollicité.
    level_shared = getattr(obj, 'visibility', ScopedVisibility.VIS_PRIVATE) != ScopedVisibility.VIS_PRIVATE
    asked_alone = {p.pk for p in persons}

    def eligible(users):
        return [u for u in users if u.pk not in excluded and u.pk not in asked_alone]

    # Les administrateurs de la MÊME sorte de compte que le propriétaire (`administrators(like=…)`) :
    # la cession d'un compte de test ne sollicite pas une personne (2026-12-24).
    admins = eligible(administrators(like=owner))
    # Le niveau répond par ses RESPONSABLES (marche M3, `permissions.level_managers`), à défaut par
    # les administrateurs.
    level_heirs = (eligible(level_managers(obj, like=owner)[0]) or admins) if level_shared else []
    stages = ([('level', level_heirs)] if level_shared else []) + [('person', [p]) for p in persons]
    if not level_shared:
        stages.append(('admins', admins))
    return [(reason, heirs) for reason, heirs in stages if heirs]


def _offer_next(owner, obj, surface: str) -> list:
    """Propose la propriété de `obj` à l'étape suivante (`_stages`) et la prévient. Rend les
    héritiers sollicités — vide quand il n'y a plus personne."""
    from django.conf import settings

    from wama.accounts import limits
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.services.sharing import _family_label, _tell_person
    from wama.common.utils.preview_registry import PreviewRegistry
    objects = _ceded_objects(obj, PreviewRegistry.get_model(surface) if surface else None)
    if 0 < len(_shared_part(obj, objects)) < len(objects):
        return []            # partagé autrement depuis la première proposition : il revient à son propriétaire
    stages = _stages(owner, obj)
    if not stages:
        return []
    reason, heirs = stages[0]
    days = limits.general_rule(limits.SHARE_ANSWER_DAYS)
    for heir in heirs:
        offer = ObjectGrant.objects.create(object_type=obj._meta.label, object_id=obj.pk,
                                           surface=surface, beneficiary=heir,
                                           level=ObjectGrant.LEVEL_OWN, offered=True,
                                           state=ObjectGrant.STATE_OFFERED, granted_by=owner)
        _tell_person(heir, CESSION_KIND,
                     f"{owner.username} se dessaisit de « {_label(obj)} » : le reprendre ?",
                     f"{_family_label(obj)}. {STAGE_REASONS[reason]}Acceptez pour en devenir propriétaire — ses "
                     f"fichiers vous suivent, ses autres partages restent ; refusez, et la "
                     f"proposition passe à la personne suivante. Sans réponse sous {days} jours, "
                     f"elle passe aussi.", request_page_url(offer), obj)
    return heirs


def place_of(target) -> str:
    """Où le propriétaire de `target` (un élément, un lot, ou leur modèle) le trouve : sa file, ou la page de
    sa surface (un asset de la médiathèque)."""
    from wama.common.app_registry import app_identity
    from wama.common.models import BatchMixin
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.preview_registry import PreviewRegistry
    model = target if isinstance(target, type) else type(target)
    if issubclass(model, BatchMixin) or batch_model_for(model) is not None:
        return 'votre file'
    return f"votre page « {app_identity(PreviewRegistry.key_of(model) or model._meta.app_label)['label']} »"


def _give_back(owner, obj) -> None:
    """Personne n'a repris `obj` : il revient à son propriétaire (plus aucune proposition n'attend,
    `relinquished_ids` ne l'écarte plus), qui en est prévenu."""
    from wama.common.services.access_requests import _label
    from wama.common.services.sharing import _family_label, instance_page
    from wama.common.utils.notifications import notify_in_app
    notify_in_app([owner], 'ownership_returned',
                  f"Personne n'a repris « {_label(obj)} » : il vous revient",
                  body=(f"{_family_label(obj)} : vous vous en étiez dessaisi, et personne ne l'a "
                        f"accepté. Il est de nouveau dans {place_of(obj)} ; pour le supprimer, retirez "
                        "d'abord ses partages."),
                  url=instance_page(obj) or '', app=obj._meta.app_label, item=obj)


#: Le refus d'un dessaisissement que personne ne peut reprendre (`_stages` sans étape).
NO_HEIR = ("personne d'autre ne peut le reprendre : retirez d'abord ses partages pour le supprimer")


def _cession_refusal(objects) -> str:
    """Pourquoi ces éléments PARTAGÉS ne peuvent changer de propriétaire maintenant — '' quand rien ne
    s'y oppose. Lu par le geste (`_relinquish`) et, avant lui, par sa confirmation
    (`removal_notice`)."""
    from wama.common.services.process_runs import OPEN_STATES
    if any(getattr(o, 'status', '') in OPEN_STATES for o in objects):
        # La reprise le TRANSFÈRE (`_check_transferable`) : un traitement en cours ne change pas de
        # main — l'arrêter d'abord, comme on le ferait avant « Transférer à… ».
        return ("traitement en cours : arrêtez-le d'abord — partagé, il ne se retire pas, il change "
                "de propriétaire")
    subject = next((s for s in (consent_subject(o) for o in objects) if s), '')
    if subject:
        # « Transférer à… » est au menu d'une card ; hors des files, seul le retrait des partages reste.
        cede = "cédez-le par « Transférer à… », ou " if place_of(objects[0]) == 'votre file' else ''
        return (f"cet élément partagé contient {subject} : il ne change pas de propriétaire sans votre "
                f"consentement — {cede}retirez d'abord ses partages pour le supprimer")
    from wama.common.models import owner_field_of
    from wama.common.services.protection import held_by_another
    owner = getattr(objects[0], owner_field_of(type(objects[0])), None) if objects else None
    if owner is not None and (reason := held_by_another(owner, objects)):
        return f"{reason} — retirez d'abord ses partages pour le supprimer"      # personne ne pourrait l'accepter
    return ''


def _relinquish(target, element_model) -> dict | None:
    """Le propriétaire de `target` (une card, ou un lot de `element_model`) s'en DESSAISIT. None
    quand rien n'est partagé : le retrait ordinaire suit. Sinon un compte-rendu
    `{'relinquished': True, 'heirs': [...], 'message'}` ; lève `RefusDePartage` en disant pourquoi
    l'élément ne peut changer de propriétaire (une personne qu'il porte, personne pour le reprendre) —
    rien n'est alors retiré."""
    from django.contrib.auth import get_user_model
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.utils.batch_common import batch_model_for, batch_of
    from wama.common.utils.preview_registry import PreviewRegistry
    owner = get_user_model().objects.filter(pk=owner_id_of(target)).first()
    if owner is None:
        return None
    is_lot = element_model is not None and type(target) is batch_model_for(element_model)
    objects = _ceded_objects(target, element_model)
    shared = _shared_part(target, objects)
    if not shared:
        return None
    from wama.common.services.share_removal import removal_pending
    # Une card d'un lot dont la reprise ou le retrait attend n'en sort pas (rétention, 2026-12-27).
    lot = None if is_lot else batch_of(target)
    if removal_pending(target) or (lot is not None and removal_pending(lot)):    # retrait pour tous (M2)
        return {'relinquished': True, 'already': True, 'heirs': [],
                'message': "Son retrait pour tous attend encore des réponses : rien à refaire."}
    waiting = _cession_lines(target).filter(state=ObjectGrant.STATE_OFFERED)
    if lot is not None and not waiting.exists():
        waiting = _cession_lines(lot).filter(state=ObjectGrant.STATE_OFFERED)
    if waiting.exists():                      # déjà en cours : le geste ne se répète pas
        return {'relinquished': True, 'already': True,
                'heirs': [g.beneficiary.username for g in waiting.select_related('beneficiary')],
                'message': "Vous vous en êtes déjà dessaisi : sa reprise attend une réponse."}
    if len(shared) < len(objects):
        return _relinquish_some(owner, shared, element_model, others=len(objects) - 1 - len(shared))
    refusal = _cession_refusal(objects)
    if refusal:
        raise RefusDePartage(refusal)
    surface = PreviewRegistry.key_of(element_model) if element_model is not None else ''
    with transaction.atomic():
        if not is_lot:
            leave_lot(target, owner)          # une card d'un lot de plusieurs : elle seule part
        heirs = _offer_next(owner, target, surface)
        if not heirs:
            raise RefusDePartage(NO_HEIR)
    names = ', '.join(h.username for h in heirs[:3]) + (' …' if len(heirs) > 3 else '')
    logger.info('[relinquish] %s#%s : %s se dessaisit, proposé à %s', target._meta.label,
                target.pk, owner.username, names)
    return {'relinquished': True, 'heirs': [h.username for h in heirs],
            'message': (f"Partagé : vous vous en dessaisissez. Il reste chez ceux qui l'ont reçu ; "
                        f"{names} peut le reprendre (proposition envoyée).")}


def _some_refusal(owner, cards) -> str:
    """Pourquoi `cards`, cédées une à une, ne peuvent pas l'être TOUTES — '' sinon."""
    return _cession_refusal(cards) or ('' if all(_stages(owner, card) for card in cards) else NO_HEIR)


def _relinquish_some(owner, cards, element_model, others: int) -> dict:
    """D'un lot qui ne se cède pas d'un bloc (`_shared_part`), seules `cards` changent de main, chacune
    sortie du lot ; `partial` dit à l'appelant de retirer ce qui en reste, s'il en reste (`others` cards non
    partagées).
    Toutes ou aucune, et jugées AVANT la première proposition : elle prévient son héritier aussitôt, et
    un refus de la suivante l'aurait laissé avec une demande qui n'existe plus."""
    refusal = _some_refusal(owner, cards)
    if refusal:
        raise RefusDePartage(refusal)
    with transaction.atomic():
        reports = [_relinquish(card, element_model) for card in cards]
    heirs = sorted({heir for report in reports for heir in report['heirs']})
    return {'relinquished': True, 'partial': others > 0, 'heirs': heirs,
            'message': (f"{len(cards)} de ses cards étaient partagées : vous vous en dessaisissez, elles "
                        f"restent chez ceux qui les ont reçues ; {', '.join(heirs[:3])}"
                        f"{' …' if len(heirs) > 3 else ''} peut les reprendre (proposition envoyée)."
                        + (" Les autres sont supprimées." if others else ''))}


def _ceded_objects(target, element_model) -> list:
    """Ce que la cession de `target` emporte (dessaisissement, reprise acceptée) : un lot avec ses
    cards, sinon la card seule."""
    from wama.common.utils.batch_common import batch_elements, batch_model_for
    if element_model is not None and type(target) is batch_model_for(element_model):
        return [target, *batch_elements(target, element_model)]
    return [target]


def relinquish_element(element) -> dict | None:
    """Le retrait d'une card PARTAGÉE (`item_views.discard_element`) : son propriétaire s'en
    dessaisit — avec son lot quand elle en est la seule card. None si rien n'est partagé."""
    return _relinquish(_entry_to_cede(element), type(element))


def ceded_on_removal(element) -> bool:
    """Le retrait de `element` le CÈDE-t-il au lieu de l'effacer : ce qu'il emporte (`_entry_to_cede`)
    est-il partagé en ce moment ? La décision de `relinquish_element`, lue AVANT le geste — le
    préavis de la rétention ne nomme pas ce que la purge laissera vivre chez d'autres (2026-12-25)."""
    return _shared_now(_ceded_objects(_entry_to_cede(element), type(element)))


def removal_notice(user, entries, element_model) -> dict:
    """Ce que la confirmation d'un retrait dit du PARTAGE (2026-12-27, demande de Fabien) : la fenêtre
    annonçait « définitive » la suppression d'une card partagée, que son propriétaire ne fait que CÉDER
    (`relinquish_element`, `relinquish_lot`). `entries` : ce que le geste retire — une card, un lot, ou
    les cards de la file, chacune décidée comme le geste la décide.

    Rend `{'ceded': [ce qui est cédé, lots compris], 'stuck': [les entrées qui ne le peuvent pas], 'text',
    'refused', 'partial'}` : `text` ce qui arrivera, '' quand rien n'est partagé ; `refused` le motif quand
    la SEULE entrée visée ne peut pas l'être ; `partial` : un lot dont une partie seulement est partagée —
    le reste est bien supprimé (toutes partagées, mais pas de la même façon : rien ne l'est)."""
    from wama.common.services.share_removal import _person_for_owner
    from wama.common.utils.batch_common import batch_model_for
    lot_model = batch_model_for(element_model)
    ceded, refusals, stuck, kept_by, some, others = [], [], [], set(), False, 0
    if len(entries) > 1:                          # une file : ne décider une à une que les candidates
        maybe = maybe_ceded_ids(element_model._default_manager.filter(
            pk__in=[e.pk for e in entries]), user.pk)
        looked = [e for e in entries if e.pk in maybe]
    else:
        looked = entries
    for entry in looked:
        target = entry if type(entry) is lot_model else _entry_to_cede(entry)
        objects = _ceded_objects(target, element_model)
        shared = _shared_part(target, objects)
        if not shared:
            continue
        some = len(shared) < len(objects)
        others = len(objects) - 1 - len(shared) if some else 0
        ceded += shared
        refusals.append(_some_refusal(user, shared) if some else
                        _cession_refusal(shared) or ('' if _stages(user, target) else NO_HEIR))
        if refusals[-1]:
            stuck.append(entry)
        # Nommées comme partout : un partage TRANSMIS avec l'élément ne dit pas à qui.
        kept_by.update(_person_for_owner(shared, p) for p in _persons_in_force(shared, exclude=user))
    if not refusals:
        return {'ceded': [], 'stuck': [], 'text': '', 'refused': '', 'partial': False}
    names = sorted(kept_by)
    who = f" ({', '.join(names[:3])}{' …' if len(names) > 3 else ''})" if names else ''
    if len(entries) == 1 and some:
        text = ((f"{len(ceded)} de ses cards sont partagées : elles" if others else
                 f"Ses {len(ceded)} cards sont partagées, pas de la même façon : elles")
                + " ne seront pas supprimées. Vous vous en dessaisissez, chacune reste chez ceux qui l'ont "
                + f"reçue{who}" + (" ; les autres sont supprimées." if others else "."))
    elif len(entries) == 1:
        text = (f"Il est partagé : il ne sera pas supprimé. Vous vous en dessaisissez — il quitte "
                f"{place_of(element_model)}, reste chez ceux qui l'ont reçu{who}, et l'un d'eux pourra le reprendre. Pour le "
                "retirer aussi chez eux : « Supprimer pour tous… » ou « Effacer partout (RGPD)… », sur "
                "la page « Partages ».")
    else:
        text = (f"{len(refusals)} élément(s) partagé(s) ne seront pas supprimés : vous vous en "
                f"dessaisissez, ils restent chez ceux qui les ont reçus{who}."
                + (f" {len(stuck)} d'entre eux ne peuvent pas changer de propriétaire maintenant et "
                   "restent dans votre file." if stuck else ''))
    return {'ceded': ceded, 'stuck': stuck, 'text': text,
            'refused': refusals[0] if len(entries) == 1 else '',
            'partial': len(entries) == 1 and others > 0}


def maybe_ceded_ids(qs, user_id) -> set:
    """Les éléments de `qs` (à `user_id`) que leur retrait PEUT céder (`ceded_on_removal`) : partagés
    eux-mêmes, ou rangés dans un LOT partagé de ce compte — la lecture de `_shared_now`, faite en
    groupe. Hors de cet ensemble, aucun ne se cède : le préavis de la rétention compte le reste en SQL
    et ne décide un à un que ceux-là (2026-12-25 — il lisait au plus 1 000 cards par modèle)."""
    from django.db.models import Q

    from wama.common.models import ObjectGrant, ScopedVisibility, owner_field_of
    from wama.common.utils.batch_common import batch_elements, batch_model_for

    def shared(model, base):
        granted = ObjectGrant.in_force().filter(
            object_type=model._meta.label, beneficiary__isnull=False,
            level__in=ObjectGrant.VISIBLE_LEVELS).values('object_id')
        q = Q(pk__in=granted)
        if any(f.name == 'visibility' for f in model._meta.concrete_fields):
            q |= ~Q(visibility=ScopedVisibility.VIS_PRIVATE)
        return base.filter(q)

    ids = set(shared(qs.model, qs).values_list('pk', flat=True))
    lot_model = batch_model_for(qs.model)
    if lot_model is not None:
        lots = lot_model._default_manager.filter(**{f'{owner_field_of(lot_model)}_id': user_id})
        in_lots = {e.pk for lot in shared(lot_model, lots) for e in batch_elements(lot, qs.model)}
        if in_lots:
            ids |= set(qs.filter(pk__in=in_lots).values_list('pk', flat=True))
    return ids


def relinquish_lot(lot, element_model) -> dict | None:
    """Le retrait d'un LOT partagé (`batch_views.batch_delete`) : lot et cards ensemble — ou ses seules
    cards partagées, sorties de lui, quand les autres ne le sont pas (`partial`, `_relinquish_some`)."""
    return _relinquish(lot, element_model)


def relinquished_element_ids(user, element_model) -> set:
    """Les cards de `element_model` dont `user` se dessaisit — elles-mêmes, ou par leur lot. Lu par
    ce que sa file lance ou retire (`ItemStart.queue`) et par l'enveloppe des cards hors lot
    (`batch_common.auto_wrap_orphans`) : une card sortie de son lot ne s'y range plus chez lui."""
    from wama.common.models import ObjectGrant
    from wama.common.utils.batch_common import batch_elements, batch_model_for
    ids = set(ObjectGrant.relinquished_ids(user, element_model).values_list('object_id', flat=True))
    lot_model = batch_model_for(element_model)
    if lot_model is not None:
        lot_ids = ObjectGrant.relinquished_ids(user, lot_model).values_list('object_id', flat=True)
        for lot in lot_model._default_manager.filter(pk__in=list(lot_ids)):
            ids.update(e.pk for e in batch_elements(lot, element_model))
    return ids


def answer_cession(user, grant, accept: bool) -> dict:
    """L'HÉRITIER accepte ou refuse de reprendre un élément dont le propriétaire se dessaisit
    (`access_requests.answer_offer` l'y renvoie pour une proposition de PROPRIÉTÉ). Accepter cède
    l'élément (`transfer_card` / `transfer_lot`, ses partages gardés), clôt ses propres droits de
    lecture sur lui (il en est propriétaire) et retire les propositions faites en même temps ;
    refuser passe à l'étape suivante quand plus personne de la sienne n'attend."""
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import (AccessRequestRefused, _label, close_request,
                                                      target, withdraw_offers)
    from wama.common.services.sharing import _family_label, instance_page
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.notifications import notify_in_app
    from wama.common.utils.media_paths import copies_undone_on_failure
    from wama.common.utils.preview_registry import PreviewRegistry
    report = {}
    with copies_undone_on_failure(), transaction.atomic():
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if grant.state != ObjectGrant.STATE_OFFERED:
            raise AccessRequestRefused('cette proposition a déjà reçu une réponse')
        if grant.beneficiary_id != getattr(user, 'pk', None):
            raise AccessRequestRefused('seul son destinataire répond à une proposition')
        obj, owner = target(grant), grant.granted_by
        if obj is None or owner is None or owner_id_of(obj) != owner.pk:
            raise AccessRequestRefused("l'élément proposé n'est plus à reprendre")
        if accept:
            element_model = PreviewRegistry.get_model(grant.surface) if grant.surface else None
            is_lot = element_model is not None and type(obj) is batch_model_for(element_model)
            objects = _ceded_objects(obj, element_model)
            report = (transfer_lot(owner, obj, element_model, user, keep_shares=True, accepted=True) if is_lot
                      else transfer_card(owner, obj, user, keep_shares=True, accepted=True))
            close_request(grant, owner, ObjectGrant.STATE_GRANTED)
            withdraw_offers(_cession_lines(obj).exclude(pk=grant.pk))
            take_over(owner, user, obj, objects)
        else:
            close_request(grant, owner, ObjectGrant.STATE_REFUSED)
            if not _cession_lines(obj).filter(state=ObjectGrant.STATE_OFFERED).exists():
                if not _offer_next(owner, obj, grant.surface):
                    _give_back(owner, obj)
    if accept:
        notify_in_app([owner], 'ownership_taken',
                      f"{user.username} a repris « {_label(obj)} »",
                      body=(f"{_family_label(obj)} : il est désormais à {user.username}, avec ses "
                            "fichiers ; ses autres partages restent."),
                      url=instance_page(obj) or '', app=obj._meta.app_label, item=obj)
    return {'state': grant.state, **report}


def take_over(owner, user, obj, objects, said: str = '') -> None:
    """`user` vient de recevoir `obj` (et ses `objects`) avec ses partages (`keep_shares`) : ses propres droits de
    lecture sur lui se closent — il en est propriétaire —, et ceux qui le GARDENT l'apprennent : un changement de main
    ne se fait pas dans leur dos (2026-12-23, proposition validée par Fabien). Une reprise acceptée, et l'élément d'un
    compte supprimé que personne n'a repris (`accounts.closure`, qui le dit : `said`)."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant, ReceivedEntry
    from wama.common.services.access_requests import _label
    from wama.common.services.sharing import _family_label, instance_page
    from wama.common.utils.notifications import notify_in_app
    mine = Q()
    for o in objects:
        mine |= Q(object_type=o._meta.label, object_id=o.pk)
    ObjectGrant.in_force().filter(mine, beneficiary=user, level__in=ObjectGrant.VISIBLE_LEVELS).update(
        state=ObjectGrant.STATE_REVOKED, answered_at=timezone.now(), through_binder=None)
    ReceivedEntry.objects.filter(mine, recipient=user).delete()
    keepers = _persons_in_force(objects, exclude=user)
    if keepers:
        notify_in_app(keepers, 'ownership_changed', f"« {_label(obj)} » a changé de propriétaire",
                      body=(f"{_family_label(obj)} : "
                            + (said or f"{owner.username} s'en est dessaisi, {user.username} l'a repris.") + " "
                            "Votre accès reste le même ; il ne peut vous être retiré qu'avec votre accord."),
                      url=instance_page(obj) or '', app=obj._meta.app_label, item=obj)


def _persons_in_force(objects, exclude=None) -> list:
    """Les personnes qui ont un droit de lecture EN VIGUEUR sur l'un des `objects`, une fois chacune,
    dans l'ordre de partage — `exclude` écarté."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant
    q = Q(pk__in=[])
    for o in objects:
        q |= Q(object_type=o._meta.label, object_id=o.pk)
    persons, seen = [], {getattr(exclude, 'pk', None)}
    for g in (ObjectGrant.in_force().filter(q, beneficiary__isnull=False,
                                            level__in=ObjectGrant.VISIBLE_LEVELS)
              .select_related('beneficiary').order_by('created_at')):
        if g.beneficiary_id not in seen:
            seen.add(g.beneficiary_id)
            persons.append(g.beneficiary)
    return persons


def answer_deadlines(now=None) -> dict:
    """Chaque nuit (`common.share_answer_deadlines`) : une proposition de PROPRIÉTÉ sans réponse
    est relancée une fois après `share_reminder_days`, et passe au suivant après
    `share_answer_days` — close « retirée », jamais acceptée par le silence. Rend les comptes."""
    from datetime import timedelta

    from django.conf import settings

    from wama.accounts import limits
    from wama.common.models import Notification, ObjectGrant, Project
    from wama.common.services.access_requests import _label, close_request, request_page_url, target
    from wama.common.services.projects import transfer_deadlines
    from wama.common.services.sharing import _tell_person
    from wama.common.utils.notifications import notify_in_app
    now = now or timezone.now()
    days = limits.general_rule(limits.SHARE_ANSWER_DAYS)
    remind = limits.general_rule(limits.SHARE_REMINDER_DAYS)
    done = {'given_back': 0, **transfer_deadlines(now)}       # un projet a ses délais : personne après un refus
    waiting = (ObjectGrant.objects.filter(offered=True, level=ObjectGrant.LEVEL_OWN,
                                          state=ObjectGrant.STATE_OFFERED).exclude(object_type=Project._meta.label)
               .select_related('beneficiary', 'granted_by').order_by('created_at'))
    for grant in waiting:
        obj, url = target(grant), request_page_url(grant)
        if obj is None:
            continue                          # l'élément a disparu : `forget_orphans` la clôt
        if now - grant.created_at >= timedelta(days=days):
            with transaction.atomic():
                close_request(grant, grant.granted_by, ObjectGrant.STATE_REVOKED)
                notify_in_app([grant.beneficiary], 'ownership_expired',
                              f"Délai dépassé pour reprendre « {_label(obj)} »",
                              body="Sans réponse, la proposition est passée à la personne suivante.",
                              url=url)
                done['expired'] += 1
                if (grant.granted_by is not None and not _cession_lines(obj)
                        .filter(state=ObjectGrant.STATE_OFFERED).exists()):
                    if not _offer_next(grant.granted_by, obj, grant.surface):
                        _give_back(grant.granted_by, obj)
                        done['given_back'] += 1
        elif (now - grant.created_at >= timedelta(days=remind) and not Notification.objects.filter(
                recipient=grant.beneficiary, kind=REMINDER_KIND, url=url).exists()):
            left = days - (now - grant.created_at).days
            _tell_person(grant.beneficiary, REMINDER_KIND,
                         f"Rappel : reprendre « {_label(obj)} » ?",
                         f"{getattr(grant.granted_by, 'username', '?')} s'en est dessaisi et vous "
                         f"le propose. Sans réponse sous {left} jour(s), la proposition passe à la "
                         "personne suivante.", url, obj)
            done['reminded'] += 1
    # Le même passage tient les délais des demandes de RETRAIT POUR TOUS (marche M2).
    from wama.common.services.share_removal import removal_deadlines
    for key, count in removal_deadlines(now).items():
        done[key] = done.get(key, 0) + count
    # Et l'ÉCHÉANCE des partages à une personne (2026-12-23, `sharing.expire_shares`).
    from wama.common.services.sharing import expire_shares
    done.update(expire_shares(now))
    return done
