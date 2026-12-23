"""Le RETRAIT POUR TOUS d'un élément partagé — marche M2 de `WAMA_COLLABORATION §4.8` (2026-12-23).

Décisions de Fabien du 2026-12-23 : *supprimer, pour le propriétaire, ne retire que SON accès*
(marche M1, `card_transfer` § « SE DESSAISIR ») ; retirer l'élément AUSSI chez ceux qui l'ont reçu
est un geste EXPLICITE, une DEMANDE à laquelle chaque partage consent, pris séparément (jamais leur
union) :
  • un partage à un NIVEAU (portée unité, projet, public) consent par ses responsables — marche M3,
    à construire —, d'ici là par un administrateur ; il parle pour les membres du niveau, y compris
    ceux qui l'avaient reçu personnellement (« le niveau tient la priorité ») ;
  • chaque personne hors du niveau consent elle-même.
Un REFUS, ou le silence au-delà du délai (`share_answer_days`, relance à `share_reminder_days`), fait
d'une demande à une personne un LITIGE : un administrateur tranche (« le retrait non consenti passe à
un administrateur » ; jamais « le silence vaut accord », écarté par le concile). Le niveau qui refuse
ou se tait garde l'élément.

Quand plus rien n'attend : retiré chez tous → l'élément est SUPPRIMÉ, par le geste de retrait de sa
file (`batch_views.discard_entry`) ; gardé par certains → son propriétaire s'en DESSAISIT (M1), la
reprise leur est proposée.

La demande est une ligne `ObjectGrant` (niveau `remove`, `offered`, son auteur en `granted_by`) posée
sur l'ENTRÉE de file, comme la cession de M1 : la même page, la même réponse
(`access_requests.answer_offer`), la même cloche. Tant qu'elle attend, l'élément n'est plus dans la
file de son propriétaire (`ObjectGrant.relinquished_ids`).
"""
import logging

from django.db import transaction
from django.utils import timezone

logger = logging.getLogger(__name__)

REQUEST_KIND, REMINDER_KIND = 'removal_requested', 'removal_reminder'
ARBITRATION_KIND = 'removal_arbitration'


def _lines(obj):
    """Les demandes de retrait posées sur `obj`, quel qu'en soit l'état."""
    from wama.common.models import ObjectGrant
    return ObjectGrant.objects.filter(object_type=obj._meta.label, object_id=obj.pk, offered=True,
                                      level=ObjectGrant.LEVEL_REMOVE)


def _open(lines):
    from wama.common.models import ObjectGrant
    return lines.filter(state__in=(ObjectGrant.STATE_OFFERED, ObjectGrant.STATE_REQUESTED))


def removal_pending(obj) -> bool:
    """Le retrait pour tous de `obj` attend-il encore une réponse (d'un partage ou d'un arbitre) ?"""
    return _open(_lines(obj)).exists()


def _objects(entry, element_model) -> list:
    """L'entrée et, pour un LOT, ses éléments — ce que le retrait touche ensemble."""
    from wama.common.utils.batch_common import batch_elements, batch_model_for
    if element_model is not None and type(entry) is batch_model_for(element_model):
        return [entry, *batch_elements(entry, element_model)]
    return [entry]


def _element_model(grant):
    from wama.common.utils.preview_registry import PreviewRegistry
    return PreviewRegistry.get_model(grant.surface) if grant.surface else None


def _parties(owner, entry, objects) -> list:
    """Les PARTAGES qui doivent consentir, chacun séparément : `[(portée ou '', [User, …])]` — le
    niveau (ses administrateurs, l'auteur écarté) quand l'élément a une portée, puis chaque personne
    que cette portée ne couvre pas, dans l'ordre de partage."""
    from wama.accounts.permissions import administrators
    from wama.common.models import ScopedVisibility
    from wama.common.services.card_transfer import _covered_by_level, _persons_in_force
    persons = _persons_in_force(objects, exclude=owner)
    scope = getattr(entry, 'visibility', ScopedVisibility.VIS_PRIVATE)
    parties = []
    if scope != ScopedVisibility.VIS_PRIVATE:
        parties.append((scope, [u for u in administrators() if u.pk != owner.pk]))
        persons = [p for p in persons if not _covered_by_level(entry, p)]
    return parties + [('', [p]) for p in persons]


def _days():
    from django.conf import settings

    from wama.accounts import limits
    return limits.general_rule(limits.SHARE_ANSWER_DAYS) or settings.WAMA_SHARE_ANSWER_DAYS


def _tell_arbiters(grant, obj, why: str) -> None:
    """Un retrait non consenti passe à un administrateur : TOUS sont prévenus, sauf l'auteur de la
    demande et la personne concernée — on ne tranche pas son propre litige."""
    from wama.accounts.permissions import administrators
    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.services.sharing import _family_label, _tell_person
    excluded = {grant.granted_by_id, grant.beneficiary_id}
    for admin in administrators():
        if admin.pk not in excluded:
            _tell_person(admin, ARBITRATION_KIND,
                         f"Retrait de « {_label(obj)} » à trancher",
                         f"{_family_label(obj)}. {getattr(grant.granted_by, 'username', '?')} en a "
                         f"demandé le retrait pour tous ; une personne qui l'a reçu {why}. "
                         "Accepter le lui retire ; refuser le lui laisse.",
                         request_page_url(grant), obj)


def request_removal(user, entry, element_model) -> dict:
    """Le propriétaire de `entry` (un lot de `element_model`, ou une card seule) demande son
    RETRAIT POUR TOUS : une demande par partage (`_parties`), chacun prévenu. Rend
    `{'removal_requested': True, 'parties', 'message'}` ; lève `RefusDePartage` en disant pourquoi
    rien n'est demandé. Une cession en attente (M1) est retirée : ce geste la remplace."""
    from wama.common.models import ObjectGrant, owner_id_of, scope_ids
    from wama.common.services.access_requests import (_label, request_page_url,
                                                      withdraw_offers)
    from wama.common.services.card_transfer import _cession_lines, _shared_now
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.services.sharing import RefusDePartage, _family_label, _tell_person, scope_label
    from wama.common.utils.batch_common import batch_model_for, leave_batch
    from wama.common.utils.preview_registry import PreviewRegistry
    if owner_id_of(entry) is None or owner_id_of(entry) != getattr(user, 'pk', None):
        raise RefusDePartage("seul son propriétaire en demande le retrait pour tous")
    objects = _objects(entry, element_model)
    if removal_pending(entry):
        return {'removal_requested': True, 'already': True, 'parties': [],
                'message': "Son retrait pour tous attend déjà des réponses."}
    if not _shared_now(objects):
        raise RefusDePartage("il n'est partagé avec personne : sa 🗑 le supprime")
    if any(getattr(o, 'status', '') in OPEN_STATES for o in objects):
        raise RefusDePartage("traitement en cours : arrêtez-le d'abord")
    parties = _parties(user, entry, objects)
    if any(scope and not users for scope, users in parties):
        raise RefusDePartage("aucun administrateur ne peut répondre au nom du niveau qui l'a reçu")
    surface = PreviewRegistry.key_of(element_model) if element_model is not None else ''
    unit_id, project_id = scope_ids(entry)
    label, family, days = _label(entry), _family_label(entry), _days()
    names = []
    with transaction.atomic():
        withdraw_offers(_cession_lines(entry))
        if element_model is not None and type(entry) is not batch_model_for(element_model):
            leave_batch(entry)                # une card d'un lot de plusieurs : elle seule part
        for scope, users in parties:
            names.append(scope_label(entry) if scope else users[0].username)
            for person in users:
                # Un compte désactivé ne peut répondre : sa demande va d'emblée à l'arbitrage.
                waiting = scope or person.is_active
                row = ObjectGrant.objects.create(
                    object_type=entry._meta.label, object_id=entry.pk, surface=surface,
                    beneficiary=person, level=ObjectGrant.LEVEL_REMOVE, offered=True,
                    state=ObjectGrant.STATE_OFFERED if waiting else ObjectGrant.STATE_REQUESTED,
                    granted_by=user, visibility=scope,
                    scope_org_unit_id=unit_id if scope else None,
                    scope_project_id=project_id if scope else None)
                if not waiting:
                    _tell_arbiters(row, entry, "a un compte désactivé")
                elif scope:
                    _tell_person(person, REQUEST_KIND,
                                 f"{user.username} demande à retirer « {label} » du niveau",
                                 f"{family}. Il est partagé à « {scope_label(entry)} » : un "
                                 "administrateur répond au nom du niveau (ses responsables, quand ils "
                                 "existeront). Accepter le retire à tout le niveau, membres qui "
                                 "l'avaient reçu personnellement compris ; refuser le laisse au "
                                 f"niveau. Sans réponse sous {days} jours, le niveau le garde.",
                                 request_page_url(row), entry)
                else:
                    _tell_person(person, REQUEST_KIND,
                                 f"{user.username} demande à retirer « {label} » pour tous",
                                 f"{family}. Il vous est partagé, et ne vous sera retiré qu'avec "
                                 "votre accord. Acceptez pour le retirer de chez vous ; refusez, et "
                                 "un administrateur tranchera. Sans réponse sous "
                                 f"{days} jours, la demande passe aussi à un administrateur.",
                                 request_page_url(row), entry)
    logger.info('[removal] %s#%s : %s demande le retrait pour tous (%s)', entry._meta.label,
                entry.pk, user.username, ', '.join(names))
    return {'removal_requested': True, 'parties': names,
            'message': (f"Demande de retrait envoyée à {len(names)} partage(s). Il quitte votre "
                        "file ; il sera supprimé quand chacun aura consenti — sinon il restera chez "
                        "ceux qui le gardent.")}


def party_label(grant, obj, viewer) -> str:
    """Le PARTAGE que vise une demande de retrait, tel que `viewer` peut le lire : « le niveau … »,
    ou la personne — sauf pour l'auteur de la demande quand le partage de cette personne lui a été
    TRANSMIS (`access_requests.transmitted` : il ne sait pas qui l'a reçu, 2026-12-23)."""
    from wama.common.models import ObjectGrant
    from wama.common.services.sharing import scope_label
    if grant.visibility:
        return f"le niveau « {scope_label(obj)} »" if obj is not None else 'le niveau'
    hidden = (getattr(viewer, 'pk', None) == grant.granted_by_id and ObjectGrant.objects.filter(
        object_type=grant.object_type, object_id=grant.object_id, beneficiary_id=grant.beneficiary_id,
        level__in=ObjectGrant.VISIBLE_LEVELS).exclude(granted_by_id=grant.granted_by_id)
        .exclude(granted_by__isnull=True).exists())
    if hidden:
        return "une personne qui l'a reçu"
    return grant.beneficiary.get_full_name() or grant.beneficiary.username


def request_removal_of_element(element) -> dict:
    """Le retrait pour tous d'une card, par son ENTRÉE de file (son lot quand elle y est seule) —
    l'entrée que M1 cède (`card_transfer._entry_to_cede`)."""
    from wama.common.models import owner_id_of
    from wama.common.services.card_transfer import _entry_to_cede
    from django.contrib.auth import get_user_model
    owner = get_user_model().objects.filter(pk=owner_id_of(element)).first()
    return request_removal(owner, _entry_to_cede(element), type(element))


def _withdraw_person(objects, person, *, by=None) -> None:
    """Retire à `person` ses droits de lecture sur `objects` et son rangement ; prévenue quand
    c'est un arbitre qui a tranché (`by`), pas quand elle a consenti elle-même."""
    from django.db.models import Q
    from wama.common.models import ObjectGrant, ReceivedEntry
    from wama.common.services.access_requests import _label
    from wama.common.utils.notifications import notify_in_app
    q = Q(pk__in=[])
    for o in objects:
        q |= Q(object_type=o._meta.label, object_id=o.pk)
    ObjectGrant.in_force().filter(q, beneficiary=person, level__in=ObjectGrant.VISIBLE_LEVELS).update(
        state=ObjectGrant.STATE_REVOKED, answered_at=timezone.now())
    ReceivedEntry.objects.filter(q, recipient=person).delete()
    if by is not None and by.pk != person.pk:
        notify_in_app([person], 'access_revoked',
                      f"« {_label(objects[0])} » vous a été retiré",
                      body=(f"Son propriétaire en avait demandé le retrait pour tous ; "
                            f"{by.username}, administrateur, l'a tranché."), url='')


def _withdraw_level(entry, objects, owner) -> None:
    """Le NIVEAU consent : sa portée est retirée (l'élément redevient privé, lot et cards), et les
    membres qu'il couvrait perdent aussi ce qu'ils avaient reçu personnellement — il parlait pour
    eux. Lus AVANT de retirer la portée, qui les désigne."""
    from wama.common.models import ScopedVisibility
    from wama.common.services.card_transfer import _covered_by_level, _persons_in_force
    from wama.common.services.sharing import _porte_la_visibilite, _poser
    covered = [p for p in _persons_in_force(objects, exclude=owner) if _covered_by_level(entry, p)]
    for person in covered:
        _withdraw_person(objects, person)
    for o in objects:
        if _porte_la_visibilite(o) and getattr(o, 'visibility', '') != ScopedVisibility.VIS_PRIVATE:
            _poser(o, ScopedVisibility.VIS_PRIVATE, None, None, owner)


def answer_removal(user, grant, accept: bool) -> dict:
    """Répondre à une demande de retrait (`access_requests.answer_offer` l'y renvoie) : son
    DESTINATAIRE tant qu'elle est proposée, un ADMINISTRATEUR une fois en arbitrage. Accepter retire
    le partage qu'elle vise ; une personne qui refuse passe à l'arbitrage, un niveau qui refuse le
    garde. Quand plus rien n'attend, l'élément se règle (`_settle`)."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import ObjectGrant, owner_id_of
    from wama.common.services.access_requests import (AccessRequestRefused, close_request, target,
                                                      withdraw_offers)
    with transaction.atomic():
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if grant.state == ObjectGrant.STATE_OFFERED:
            if grant.beneficiary_id != getattr(user, 'pk', None):
                raise AccessRequestRefused('seul son destinataire répond à cette demande')
        elif grant.state == ObjectGrant.STATE_REQUESTED:
            if not is_admin_tier(user) or user.pk == grant.granted_by_id:
                raise AccessRequestRefused("seul un autre administrateur tranche ce retrait")
        else:
            raise AccessRequestRefused('cette demande a déjà reçu une réponse')
        obj, owner = target(grant), grant.granted_by
        if obj is None or owner is None or owner_id_of(obj) != owner.pk:
            raise AccessRequestRefused("l'élément n'est plus à retirer")
        element_model = _element_model(grant)
        objects = _objects(obj, element_model)
        level = bool(grant.visibility)
        arbitrated = grant.state == ObjectGrant.STATE_REQUESTED
        # `granted_by` reste l'AUTEUR de la demande (la file de son propriétaire la lit) : qui a
        # répondu se dit au journal et dans les notifications.
        if accept:
            if level:
                _withdraw_level(obj, objects, owner)
            else:
                _withdraw_person(objects, grant.beneficiary, by=user if arbitrated else None)
            close_request(grant, owner, ObjectGrant.STATE_GRANTED)
        elif level or arbitrated:
            close_request(grant, owner, ObjectGrant.STATE_REFUSED)
        else:
            grant.state = ObjectGrant.STATE_REQUESTED          # un LITIGE : un administrateur tranche
            grant.save(update_fields=['state'])
            _tell_arbiters(grant, obj, "a refusé")
        if level:                                              # un administrateur a parlé pour le niveau
            withdraw_offers(_lines(obj).filter(visibility=grant.visibility).exclude(pk=grant.pk))
        settle = not removal_pending(obj)
    logger.info('[removal] %s#%s : %s %s (%s)', obj._meta.label, obj.pk, user.username,
                'accepte' if accept else 'refuse', 'niveau' if level else 'personne')
    if settle:
        _settle(owner, obj, element_model)
    return {'state': grant.state}


def _settle(owner, entry, element_model) -> None:
    """Plus rien n'attend : retiré chez tous, l'élément est SUPPRIMÉ ; gardé par certains, son
    propriétaire s'en DESSAISIT (M1) — prévenu dans les deux cas."""
    from wama.common.services.access_requests import _label
    from wama.common.services.card_transfer import _relinquish, _shared_now
    from wama.common.services.sharing import RefusDePartage, _family_label, instance_page
    from wama.common.utils.batch_views import discard_entry
    from wama.common.utils.notifications import notify_in_app
    label, family = _label(entry), _family_label(entry)
    if not _shared_now(_objects(entry, element_model)):
        discard_entry(entry, element_model)
        notify_in_app([owner], 'removal_done', f"« {label} » est retiré pour tous",
                      body=f"{family} : chaque partage y a consenti, il est supprimé.", url='')
        return
    try:
        report = _relinquish(entry, element_model)
    except RefusDePartage as refusal:
        notify_in_app([owner], 'ownership_returned', f"« {label} » reste partagé, et vous revient",
                      body=(f"{family} : tous n'ont pas consenti à son retrait, et il ne peut changer "
                            f"de main ({refusal}). Il est de nouveau dans votre file."),
                      url=instance_page(entry) or '', app=entry._meta.app_label, item=entry)
        return
    notify_in_app([owner], 'removal_kept', f"« {label} » reste chez ceux qui le gardent",
                  body=(f"{family} : tous n'ont pas consenti à son retrait. Vous vous en dessaisissez : "
                        f"{', '.join((report or {}).get('heirs') or []) or 'un héritier'} peut le "
                        "reprendre."),
                  url='')


def removal_deadlines(now=None) -> dict:
    """Le passage de nuit (`card_transfer.answer_deadlines`) : une demande de retrait sans réponse
    est relancée une fois après `share_reminder_days` ; après `share_answer_days`, celle d'une
    PERSONNE passe à l'arbitrage, celle d'un NIVEAU se clôt (le niveau garde l'élément). Rend les
    comptes."""
    from datetime import timedelta

    from django.conf import settings

    from wama.accounts import limits
    from wama.common.models import Notification, ObjectGrant
    from wama.common.services.access_requests import (_label, close_request, request_page_url,
                                                      target, withdraw_offers)
    from wama.common.services.sharing import _tell_person
    now = now or timezone.now()
    days = _days()
    remind = limits.general_rule(limits.SHARE_REMINDER_DAYS) or settings.WAMA_SHARE_REMINDER_DAYS
    done = {'removal_reminded': 0, 'removal_escalated': 0, 'removal_kept_by_level': 0}
    to_settle = {}
    waiting = (ObjectGrant.objects.filter(offered=True, level=ObjectGrant.LEVEL_REMOVE,
                                          state=ObjectGrant.STATE_OFFERED)
               .select_related('beneficiary', 'granted_by').order_by('created_at'))
    for grant in waiting:
        grant.refresh_from_db(fields=['state'])
        if grant.state != ObjectGrant.STATE_OFFERED:
            continue                              # close avec son niveau plus haut dans la boucle
        obj, url = target(grant), request_page_url(grant)
        if obj is None:
            continue                              # l'élément a disparu : `forget_orphans` la clôt
        if now - grant.created_at >= timedelta(days=days):
            with transaction.atomic():
                if grant.visibility:
                    close_request(grant, grant.granted_by, ObjectGrant.STATE_REVOKED)
                    withdraw_offers(_lines(obj).filter(visibility=grant.visibility))
                    done['removal_kept_by_level'] += 1
                else:
                    grant.state = ObjectGrant.STATE_REQUESTED
                    grant.save(update_fields=['state'])
                    _tell_arbiters(grant, obj, f"n'a pas répondu sous {days} jours")
                    done['removal_escalated'] += 1
            to_settle[(obj._meta.label, obj.pk)] = (grant, obj)
        elif (now - grant.created_at >= timedelta(days=remind) and not Notification.objects.filter(
                recipient=grant.beneficiary, kind=REMINDER_KIND, url=url).exists()):
            left = days - (now - grant.created_at).days
            _tell_person(grant.beneficiary, REMINDER_KIND,
                         f"Rappel : retirer « {_label(obj)} » ?",
                         f"{getattr(grant.granted_by, 'username', '?')} en demande le retrait pour "
                         f"tous. Sans réponse sous {left} jour(s), "
                         + ("le niveau le garde." if grant.visibility
                            else "un administrateur tranchera."), url, obj)
            done['removal_reminded'] += 1
    for grant, obj in to_settle.values():
        if not removal_pending(obj) and grant.granted_by is not None:
            _settle(grant.granted_by, obj, _element_model(grant))
    return done
